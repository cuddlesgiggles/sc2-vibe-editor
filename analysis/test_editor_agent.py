import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from editor_agent import AgentMapEditor, audit_upload, build_parser, diff_maps, editor_capabilities, finalize_map, launch_test_map, verify_editor_open, verify_roundtrip
from galaxy_preflight import normalize_mode, run_preflight
from mapscript_generator import generate_mapscript
from semantic_diff import diff_member, diff_xml
import terrain_editor


SOURCE = HERE.parent / "mod" / "coop_melee_exp.SC2Map"
COST0 = HERE.parent / "mod" / "coop_melee_exp_cost0.SC2Map"
# 「编辑器导出的同一张图」夹具：交接压缩包里没有 analysis/gui/EditorTest_before_cost0.SC2Map
# （旧机 analysis/gui 下 0 个 .SC2Map）。这里退而用同内容、不同容器布局的
# same_unitdata_replace.SC2Map（26,016 B vs 26,872 B，成员内容逐项相同）——
# 这 5 个用例断言的是 verify_roundtrip 的成员级比对，不依赖"编辑器"本身。
# 拿到真实编辑器导出件后，把 EDITOR_EXPORT 指回去即可恢复原始覆盖。
EDITOR_EXPORT = (HERE.parent / "mod" / "runtime_acceptance" / "same_unitdata_replace.SC2Map"
                 if not (HERE / "gui" / "EditorTest_before_cost0.SC2Map").is_file()
                 else HERE / "gui" / "EditorTest_before_cost0.SC2Map")
EDITOR_SAVED = HERE.parent / "mod" / "runtime_acceptance" / "coop_melee_exp_cost0_roundtrip.SC2Map"
FINAL8 = HERE.parent / "mod" / "runtime_acceptance" / "AgentImmortalZeroCost.SC2Map"
ARCADE_BASELINE = HERE.parent / "mod" / "runtime_acceptance" / "arcade_baseline.SC2Map"
UNIT_DATA = r"Base.SC2Data\GameData\UnitData.xml"
ABIL_DATA = r"Base.SC2Data\GameData\AbilData.xml"


def _python_env():
    """Subprocesses must emit UTF-8 regardless of the harness stdout code page."""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def header_dependencies(editor):
    data = editor.read("DocumentHeader")
    count = struct.unpack_from("<I", data, 44)[0]
    position = 48
    dependencies = []
    for _ in range(count):
        end = data.index(0, position)
        dependencies.append(data[position:end].decode("utf-8"))
        position = end + 1
    return dependencies


class AgentMapEditorTests(unittest.TestCase):
    def setUp(self):
        self.source_hash = hashlib.sha256(SOURCE.read_bytes()).hexdigest()

    def tearDown(self):
        self.assertEqual(self.source_hash, hashlib.sha256(SOURCE.read_bytes()).hexdigest())

    def test_inspect_and_validate(self):
        with AgentMapEditor(SOURCE) as editor:
            info = editor.inspect()
            self.assertEqual(36, info["block_count"])
            self.assertIn(UNIT_DATA, [row["name"] for row in info["members"]])
            result = editor.validate()
            self.assertEqual("ok", result["attributes"])
            self.assertEqual("ok", result["bet"])
            self.assertEqual("ok", result["het"])
            self.assertEqual("ok", result["header_md5"])
            self.assertEqual("ok", result["unit_data"])
            self.assertEqual("ok", result["triggers"])
            self.assertEqual("ok", result["mapscript"])
            self.assertEqual([], result["mapscript_stale"])
            self.assertEqual([], result["mapscript_unchecked"])
            self.assertEqual("ok", result["objects"])
            self.assertEqual("not-present", result["regions"])
            self.assertEqual("ok", result["map_info"])
            self.assertEqual("ok", result["document_info"])
            self.assertEqual("ok", result["preload"])
            listing = editor.trigger_list()
            calls = {call["id"]: call for call in listing["calls"]}
            self.assertEqual(5, len(listing["native_functions"]))
            self.assertEqual({
                "F9159EE0": "TriggerAddEventMapInit",
                "EE0C475B": "MeleeInitResources",
                "3F7F066A": "MeleeInitUnits",
                "748B9C48": "MeleeInitAI",
                "C57C2051": "MeleeInitOptions",
            }, {call_id: call["name"] for call_id, call in calls.items()})
            self.assertTrue(all(call["name_source"] == "mapscript" for call in calls.values()))

    def test_single_unit_rewrite_updates_raw_md5(self):
        from inplace_patch import MPQInPlace
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "raw-md5.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.replace("MapScript.galaxy", b"// custom script\n", out)
                editor.validate(out)
            mapped = MPQInPlace(str(out))
            try:
                index = mapped._find_named_block("MapScript.galaxy")
                offset, compressed_size, _, _ = mapped.blocks[index]
                expected = hashlib.md5(bytes(mapped.raw[offset:offset + compressed_size])).digest()
                actual = bytes(mapped.raw[offset + compressed_size:offset + compressed_size + 16])
                self.assertEqual(expected, actual)
            finally:
                mapped.a.file.close()

    def test_multi_sector_crc_rewrite_updates_raw_md5(self):
        """t3Terrain 是 0x84000200（SECTOR_CRC 非 SINGLE_UNIT），也带块后 MD5。

        旧规则只看 0x01000000 会漏掉它，导致游戏 SFileReadFile 报
        HandleMD5BlockError / e_fileCorrupt。
        """
        from inplace_patch import MPQInPlace
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "terrain-md5.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                data = editor.read("t3Terrain.xml")
                root = ET.fromstring(data)
                height_map = root.find("heightMap")
                height_map.set("uvtiling", "6.000000 6.000000 0.000000 0.000000 ")
                new_data = ET.tostring(root, encoding="utf-8", xml_declaration=False)
                editor.replace("t3Terrain.xml", new_data, out)
                editor.validate(out)
            mapped = MPQInPlace(str(out))
            try:
                index = mapped._find_named_block("t3Terrain.xml")
                offset, compressed_size, size, flags = mapped.blocks[index]
                self.assertEqual(0x04000000, flags & 0x04000000)
                self.assertEqual(0, flags & 0x01000000)
                self.assertTrue(mapped.has_trailing_md5(index))
                expected = hashlib.md5(bytes(mapped.raw[offset:offset + compressed_size])).digest()
                actual = bytes(mapped.raw[offset + compressed_size:offset + compressed_size + 16])
                self.assertEqual(expected, actual)
                self.assertEqual(new_data, mapped._decompress(index))
                self.assertEqual(len(new_data), size)
            finally:
                mapped.a.file.close()

    def test_sector_crc_compress_keeps_empty_crc_slot(self):
        """0x04000000 的扇区表必须是 n+2 项、最后两项相等（空 CRC 扇区槽）。"""
        from inplace_patch import MPQInPlace
        mapped = MPQInPlace(str(SOURCE))
        try:
            sector_size = 512 << mapped.hdr["sector_size_shift"]
            content = b"x" * (sector_size * 2 + 10)
            payload = mapped._compress(content, 0x84000200)
            count = (len(content) + sector_size - 1) // sector_size
            offsets = struct.unpack_from("<%dI" % (count + 2), payload, 0)
            self.assertEqual(len(payload), offsets[-1])
            self.assertEqual(offsets[-1], offsets[-2])
            self.assertEqual(len(payload), offsets[0] + sum(
                len(payload[offsets[i]:offsets[i + 1]]) for i in range(count)))
            rebuilt = struct.pack("<%dI" % (count + 2), *offsets) + payload[offsets[0]:]
            self.assertEqual(content, b"".join(
                mapped._inflate(rebuilt[offsets[i]:offsets[i + 1]]) for i in range(count)))
        finally:
            mapped.a.file.close()

    def test_terrain_set_cli_noop_and_refuses_dim(self):
        import contextlib
        import io
        import sc2_editor
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "in.SC2Map"
            source.write_bytes(SOURCE.read_bytes())
            with AgentMapEditor(SOURCE) as editor:
                root = ET.fromstring(editor.read("t3Terrain.xml"))
                texture_set = root.find("heightMap/textureSetList/textureSet")
            name = texture_set.get("name")
            noop = Path(td) / "noop.SC2Map"
            with contextlib.redirect_stdout(io.StringIO()):
                code = sc2_editor.main(["terrain-set", str(source), str(noop),
                                        "--texture-set", "0=" + name])
            self.assertEqual(0, code)
            self.assertEqual(SOURCE.read_bytes(), noop.read_bytes())
            refused = Path(td) / "refused.SC2Map"
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "拒绝修改 dim"):
                    sc2_editor.main(["terrain-set", str(source), str(refused),
                                     "--dim", "64 64 "])
            self.assertFalse(refused.exists())

    def test_validate_rejects_missing_raw_md5(self):
        from inplace_patch import MPQInPlace
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "missing-raw-md5.SC2Map"
            out.write_bytes(SOURCE.read_bytes())
            mapped = MPQInPlace(str(out))
            index = mapped._find_named_block("MapScript.galaxy")
            offset, compressed_size, _, _ = mapped.blocks[index]
            mapped.raw[offset + compressed_size:offset + compressed_size + 16] = b"\x00" * 16
            mapped.a.file.close()
            out.write_bytes(bytes(mapped.raw))
            with AgentMapEditor(out) as editor:
                with self.assertRaisesRegex(Exception, "单文件原始 MD5"):
                    editor.validate()

    def test_validate_editor_saved_map_without_catalog(self):
        with AgentMapEditor(EDITOR_SAVED) as editor:
            result = editor.validate()
            self.assertEqual("ok", result["attributes"])
            self.assertEqual("ok", result["bet"])
            self.assertEqual("ok", result["het"])
            self.assertEqual("not-present", result["unit_data"])
            self.assertEqual("ok", result["objects"])

    def test_gamedata_includes_document_validator(self):
        # Base.SC2Data\GameData.xml 是数据空间清单，根是 <Includes> 而不是 <Catalog>
        valid = (b'<?xml version="1.0" encoding="utf-8"?>'
                 b'<Includes><Catalog path="GameData/UnitData.xml"/></Includes>')
        AgentMapEditor._validate_gamedata_includes_document(valid)
        with self.assertRaisesRegex(ValueError, "根元素不是 Includes"):
            AgentMapEditor._validate_gamedata_includes_document(b"<Catalog/>")
        with self.assertRaisesRegex(ValueError, "path 无效"):
            AgentMapEditor._validate_gamedata_includes_document(
                b'<Includes><Catalog path="../escape.xml"/></Includes>')

    def test_validate_attributes_accepts_zero_listfile_digest(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "zero-listfile.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                m = editor.map
                attributes = bytearray(m._decompress(m.attr_idx))
                flags = struct.unpack_from("<I", attributes, 4)[0]
                listfile_index = m._find_named_block("(listfile)")
                position = 8
                if flags & 0x1:
                    struct.pack_into("<I", attributes, position + listfile_index * 4, 0)
                    position += m.nblocks * 4
                if flags & 0x4:
                    start = position + listfile_index * 16
                    attributes[start:start + 16] = b"\x00" * 16
                offset, compressed_size, size, block_flags = m.blocks[m.attr_idx]
                self.assertEqual(size, compressed_size)
                m.raw[offset:offset + size] = attributes
                m.save(out)
            with AgentMapEditor(out) as editor:
                self.assertEqual("ok", editor.validate()["attributes"])

    def test_verify_roundtrip_normal_save_allows_unitdata_rewrite(self):
        result = verify_roundtrip(SOURCE, EDITOR_EXPORT, mode="normal-save")
        self.assertTrue(result["ok"], result["issues"])
        self.assertIn(UNIT_DATA, result["allowed_change"])
        self.assertNotIn(UNIT_DATA, result["required_unchanged"])

    def test_cli_verify_roundtrip_fails_stale_mapscript(self):
        with tempfile.TemporaryDirectory() as td:
            stale = Path(td) / "cli-stale.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.set_trigger_name("6A9FA13E", "CLI Stale", stale)
            proc = subprocess.run(
                [sys.executable, str(HERE / "editor_agent.py"), "verify-roundtrip",
                 str(SOURCE), str(stale), "--json"],
                capture_output=True, text=True, encoding="utf-8", env=_python_env())
            self.assertEqual(1, proc.returncode)
            result = json.loads(proc.stdout)
            self.assertFalse(result["ok"])
            self.assertEqual("stale", result["right_mapscript"])
            self.assertTrue(any("MapScript 一致性未通过" in issue
                                for issue in result["issues"]))

    def test_verify_roundtrip_rejects_same_path(self):
        with self.assertRaisesRegex(ValueError, "不同路径"):
            verify_roundtrip(SOURCE, SOURCE)

    def test_verify_roundtrip_accepts_exact_editor_export(self):
        result = verify_roundtrip(COST0, EDITOR_EXPORT)
        self.assertTrue(result["ok"], result["issues"])
        self.assertEqual([], result["changed"])
        self.assertEqual("ok", result["right_validation"]["mapscript"])

    def test_verify_roundtrip_enforces_unchanged_members(self):
        result = verify_roundtrip(SOURCE, EDITOR_EXPORT)
        self.assertFalse(result["ok"])
        self.assertTrue(any(UNIT_DATA in issue for issue in result["issues"]))
        allowed = verify_roundtrip(SOURCE, EDITOR_EXPORT, allow_change=[UNIT_DATA])
        self.assertTrue(allowed["ok"], allowed["issues"])

    def test_verify_roundtrip_cost_zero_gate(self):
        unit_id = "FenixTaldarinImmortal"
        passed = verify_roundtrip(COST0, EDITOR_EXPORT, expect_cost_zero=unit_id)
        self.assertTrue(passed["ok"], passed["issues"])
        self.assertEqual({"Minerals": 0, "Vespene": 0},
                         passed["cost_check"]["resources"])
        with tempfile.TemporaryDirectory() as td:
            nonzero = Path(td) / "nonzero.SC2Map"
            with AgentMapEditor(COST0) as editor:
                editor.xml_set(UNIT_DATA, "CostResource", nonzero, index="Minerals",
                               attributes={"value": "1"},
                               parent_tag="CUnit", parent_id=unit_id)
            failed = verify_roundtrip(COST0, nonzero, allow_change=[UNIT_DATA],
                                      expect_cost_zero=unit_id)
            self.assertFalse(failed["ok"])
            self.assertEqual(1, failed["cost_check"]["resources"]["Minerals"])
            self.assertTrue(any("零费用门槛未通过" in issue
                                for issue in failed["issues"]))

    def test_verify_roundtrip_rejects_stale_mapscript(self):
        with tempfile.TemporaryDirectory() as td:
            stale = Path(td) / "stale-mapscript.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.set_trigger_name("6A9FA13E", "Stale Trigger", stale)
            result = verify_roundtrip(SOURCE, stale)
            self.assertFalse(result["ok"])
            self.assertEqual("stale", result["right_mapscript"])
            self.assertTrue(any("MapScript 一致性未通过" in issue
                                for issue in result["issues"]))

    def test_cli_verify_roundtrip(self):
        proc = subprocess.run(
            [sys.executable, str(HERE / "editor_agent.py"), "verify-roundtrip",
             str(COST0), str(EDITOR_EXPORT), "--json",
             "--expect-cost-zero", "FenixTaldarinImmortal"],
            check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
        result = json.loads(proc.stdout)
        self.assertTrue(result["ok"])
        self.assertEqual("test-document", result["mode"])
        self.assertTrue(result["cost_check"]["ok"])

    def test_inspect_accepts_editor_empty_blocks(self):
        with AgentMapEditor(ARCADE_BASELINE) as editor:
            self.assertEqual(b"", editor.read("PreloadAssetDB.txt"))
            self.assertEqual(30, editor.inspect()["block_count"])

    def test_set_player_race_updates_init_map(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "protoss.SC2Map"
            with AgentMapEditor(FINAL8) as editor:
                editor.set_player_race(1, "Protoss", out)
                editor.validate(out)
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy").decode("utf-8")
                self.assertIn('PlayerSetRace(1, "Protoss");', script)
                self.assertLess(script.index("PlayerSetRace(1"), script.index("MeleeInitResources"))

    def test_ability_data_validation_rejects_rejected_schema_forms(self):
        invalid_unit_attribute = b"""<Catalog><CAbilTrain id="Train"><InfoArray index="Train4" Unit="Immortal"/></CAbilTrain></Catalog>"""
        invalid_root_flag = b"""<Catalog><CAbilTrain id="Train"><IgnoreUnitCost value="1"/></CAbilTrain></Catalog>"""
        with self.assertRaisesRegex(ValueError, "Unit 必须使用子元素"):
            AgentMapEditor._validate_ability_data_document(invalid_unit_attribute)
        with self.assertRaisesRegex(ValueError, "不允许根级 IgnoreUnitCost"):
            AgentMapEditor._validate_ability_data_document(invalid_root_flag)
        duplicate_button = b"""<Catalog><CButton id="A"/><CButton id="A"/></Catalog>"""
        with self.assertRaisesRegex(ValueError, "ButtonData.xml Catalog ID 重复"):
            AgentMapEditor._validate_catalog_document(duplicate_button, "ButtonData.xml")
        with AgentMapEditor(FINAL8) as editor:
            validation = editor.validate()
            self.assertEqual("ok", validation["abil_data"])
            self.assertEqual("ok", validation["catalog_data"]["ButtonData.xml"])

    def test_mapscript_native_call_validation_rejects_known_bad_signatures(self):
        cases = [
            (b'void InitMap(){ unit u; u = UnitCreate(1, "Immortal", 0, 1, Point(0,0), 0); }', "unitgroup"),
            (b'void InitMap(){ UnitIssueOrder(u, "Train,Train4"); }', "order"),
            (b'void InitMap(){ UnitSelect(u, true); }', "player"),
            (b'void InitMap(){ PlayerSetResource(1, "Minerals", 10); }', "PlayerSetResource"),
        ]
        for script, message in cases:
            with self.assertRaisesRegex(ValueError, message):
                AgentMapEditor._validate_mapscript_native_calls(script)
        with AgentMapEditor(FINAL8) as editor:
            AgentMapEditor._validate_mapscript_native_calls(editor.read("MapScript.galaxy"))

    def test_all_write_entrypoints_reject_invalid_catalog_before_output(self):
        invalid_ability = b"""<Catalog><CAbilTrain id="Train"><InfoArray index="Train4" Unit="Immortal"/></CAbilTrain></Catalog>"""
        with tempfile.TemporaryDirectory() as td:
            replaced = Path(td) / "replace.SC2Map"
            added = Path(td) / "add.SC2Map"
            planned = Path(td) / "plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                with self.assertRaisesRegex(ValueError, "Unit 必须使用子元素"):
                    editor.replace(ABIL_DATA, invalid_ability, replaced)
                self.assertFalse(replaced.exists())
                with self.assertRaisesRegex(ValueError, "根元素不是 Catalog"):
                    editor.add_file(r"Base.SC2Data\GameData\EffectData.xml", b"<Bad/>", added)
                self.assertFalse(added.exists())
                with self.assertRaisesRegex(ValueError, "Unit 必须使用子元素"):
                    editor.apply_plan({"operations": [{
                        "op": "replace", "member": ABIL_DATA, "text": invalid_ability.decode(),
                    }]}, planned)
                self.assertFalse(planned.exists())

    def test_configure_unit_production_builds_local_chain(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "free-train.SC2Map"
            with AgentMapEditor(FINAL8) as editor:
                with patch.object(editor, "_replace_many", wraps=editor._replace_many) as write:
                    with patch.object(editor, "replace", side_effect=AssertionError("不允许分步写入")):
                        result = editor.configure_unit_production(
                            "RoboticsFacility", "RoboticsFacilityTrain", "Immortal",
                            "AgentImmortal", out, power_position="68.5,46.5,0")
                self.assertEqual(1, write.call_count)
                self.assertTrue(result["atomic_write"])
                self.assertEqual(1, result["write_count"])
                self.assertEqual(4, len(result["members"]))
                editor.validate(out)
            with AgentMapEditor(out) as editor:
                units = ET.fromstring(editor.read(UNIT_DATA))
                unit = next(item for item in units.findall("CUnit")
                            if item.get("id") == "AgentImmortal")
                self.assertEqual("Immortal", unit.get("parent"))
                costs = {item.get("index"): int(item.get("value"))
                         for item in unit.findall("CostResource")}
                self.assertEqual({"Minerals": 0, "Vespene": 0}, costs)
                ability = ET.fromstring(editor.read(r"Base.SC2Data\GameData\AbilData.xml"))
                train = next(item for item in ability.findall("CAbilTrain")
                             if item.get("id") == "RoboticsFacilityTrain")
                info = next(item for item in train.findall("InfoArray")
                            if item.get("index") == "Train4")
                produced_unit = next(item for item in info.findall("Unit")
                                     if item.get("index") == "0")
                self.assertEqual("AgentImmortal", produced_unit.get("value"))
                audit = editor.production_audit(
                    unit_id="AgentImmortal", ability_id="RoboticsFacilityTrain")
                self.assertEqual("AgentImmortal", audit["train_unit"])
                self.assertFalse(any("未链接" in issue or "未指向" in issue
                                     for issue in audit["issues"]))
                self.assertFalse(audit["runtime_verified"])
                script = editor.read("MapScript.galaxy").decode("utf-8")
                self.assertIn('UnitCreate(1, "Pylon", 0, 1, Point(68.5, 46.5), 0);', script)
                self.assertIn('UnitCreate(1, "Zergling", 0, 3, Point(80, 80), 0);', script)

    def test_cli_configure_unit_production_is_atomic(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "cli-production.SC2Map"
            proc = subprocess.run(
                [sys.executable, str(HERE / "editor_agent.py"), "configure-unit-production",
                 str(FINAL8), str(out), "RoboticsFacility", "RoboticsFacilityTrain",
                 "Immortal", "AgentImmortal", "--power-position", "68.5,46.5,0",
                 "--issue-train-order", "--select-producer"],
                check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
            result = json.loads(proc.stdout)
            self.assertTrue(result["atomic_write"])
            self.assertEqual(1, result["write_count"])
            self.assertEqual(5, len(result["members"]))
            with AgentMapEditor(out) as editor:
                self.assertEqual("custom", editor.validate()["mapscript"])
                script = editor.read("MapScript.galaxy").decode("utf-8")
                self.assertIn("UnitIssueOrder(agentFacility, agentTrainOrder, 0);", script)
                self.assertIn("UnitSelect(agentFacility, 1, true);", script)
                self.assertFalse(any(item["id"] == result["script_producer_object_id"]
                                     for item in editor.objects_list()["objects"]))

    def test_place_power_source_enforces_owner_and_range(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "powered.SC2Map"
            with AgentMapEditor(FINAL8) as editor:
                result = editor.place_power_source(
                    "RoboticsFacility", 1, "68.5,46.5,0", out)
                self.assertEqual("1", str(result["player"]))
                self.assertLessEqual(result["distance"], 5.5)
                editor.validate(out)
                with self.assertRaises(ValueError):
                    editor.place_power_source(
                        "RoboticsFacility", 1, "90.5,90.5,0", Path(td) / "far.SC2Map")
            with AgentMapEditor(out) as editor:
                audit = editor.production_audit()
                local_facilities = [item for item in audit["facilities"] if item["local"]]
                self.assertTrue(local_facilities)
                self.assertTrue(any(item["power_sources"] for item in local_facilities))
                self.assertFalse(any("没有同玩家供能塔" in issue for issue in audit["issues"]))
                self.assertIn(3, audit["empty_computer_players"])
                cleaned = Path(td) / "cleaned.SC2Map"
                result = editor.remove_empty_computer_players(cleaned)
                self.assertEqual([3], result["removed_computer_players"])
                editor.validate(cleaned)
            with AgentMapEditor(cleaned) as editor:
                self.assertEqual([], editor.production_audit()["empty_computer_players"])

    def test_place_object_compacts_without_relocating_block(self):
        from inplace_patch import MPQInPlace
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "compact-objects.SC2Map"
            with AgentMapEditor(FINAL8) as editor:
                index = editor.map._find_named_block("Objects")
                original_offset = editor.map.blocks[index][0]
                editor.place_object("ObjectUnit", "RoboticsFacility", "67.5,49.5,0",
                                    out, object_id="42424245", player=1)
                editor.validate(out)
            check = MPQInPlace(str(out))
            try:
                self.assertEqual(original_offset,
                                 check.blocks[check._find_named_block("Objects")][0])
            finally:
                check.a.file.close()

    def test_place_start_location(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "start-location.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                before = editor.objects_list()
                numeric_ids = [int(item["id"]) for item in before["objects"]]
                result = editor.place_start_location("23.5,22.5,0", out)
                self.assertEqual(str(max(numeric_ids) + 1), result["object_id"])
                editor.validate(out)
                with self.assertRaisesRegex(ValueError, "position"):
                    editor.place_start_location("23.5,22.5", Path(td) / "bad.SC2Map")
            with AgentMapEditor(out) as editor:
                point = next(item for item in editor.objects_list()["objects"]
                             if item["id"] == result["object_id"])
                self.assertEqual("ObjectPoint", point["kind"])
                self.assertEqual("StartLoc", point["type"])
                self.assertEqual("23.5,22.5,0", point["position"])
            changed = {item["name"] for item in diff_maps(SOURCE, out)["changed"]}
            self.assertEqual({"Objects", "(attributes)"}, changed)

    def test_place_object_unit_owner_and_optional_scale(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "owned-unit.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.place_object("ObjectUnit", "Immortal", "12,13,14", out,
                                             object_id="999999999", player=1)
                editor.validate(out)
                with self.assertRaisesRegex(ValueError, "只有 ObjectUnit"):
                    editor.place_object("ObjectPoint", "Normal", "1,2,3",
                                        Path(td) / "bad-owner.SC2Map", player=1)
            with AgentMapEditor(out) as editor:
                unit = next(item for item in editor.objects_list()["objects"]
                            if item["id"] == result["object_id"])
                self.assertEqual("ObjectUnit", unit["kind"])
                self.assertEqual("Immortal", unit["type"])
                self.assertEqual("1", unit["player"])
                self.assertIsNone(unit["scale"])
            changed = {item["name"] for item in diff_maps(SOURCE, out)["changed"]}
            self.assertEqual({"Objects", "(attributes)"}, changed)

    def test_preload_add_remove(self):
        with tempfile.TemporaryDirectory() as td:
            added = Path(td) / "added-preload.SC2Map"
            removed = Path(td) / "removed-preload.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.add_preload("Unit", "AgentUnit", added)
                editor.validate(added)
            with AgentMapEditor(added) as editor:
                self.assertIn({"kind": "Unit", "id": "AgentUnit"},
                              editor.preload_list()["entries"])
                editor.remove_preload("Unit", "AgentUnit", removed)
                editor.validate(removed)
            with AgentMapEditor(removed) as editor:
                self.assertNotIn({"kind": "Unit", "id": "AgentUnit"},
                                 editor.preload_list()["entries"])

    def test_document_info_dependencies(self):
        added_dep = "bnet:Agent (Mod)/0.0/999,file:Mods/Agent.SC2Mod"
        with tempfile.TemporaryDirectory() as td:
            added = Path(td) / "added-dep.SC2Map"
            removed = Path(td) / "removed-dep.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                self.assertEqual(2, len(editor.document_info()["dependencies"]))
                editor.add_dependency(added_dep, added)
                editor.validate(added)
            added_changed = {item["name"] for item in diff_maps(SOURCE, added)["changed"]}
            self.assertEqual({"DocumentInfo", "DocumentHeader", "(attributes)"}, added_changed)
            with AgentMapEditor(added) as editor:
                dependencies = editor.document_info()["dependencies"]
                self.assertEqual(added_dep, dependencies[-1]["raw"])
                self.assertEqual(added_dep, header_dependencies(editor)[-1])
                editor.remove_dependency("file:Mods/Agent.SC2Mod", removed)
                editor.validate(removed)
            with AgentMapEditor(removed) as editor:
                dependencies = editor.document_info()["dependencies"]
                self.assertEqual(2, len(dependencies))
                self.assertFalse(any(item["file"] == "Mods/Agent.SC2Mod"
                                     for item in dependencies))
                self.assertEqual(2, len(header_dependencies(editor)))
                self.assertFalse(any("Agent.SC2Mod" in value
                                     for value in header_dependencies(editor)))
            changed = {item["name"] for item in diff_maps(SOURCE, removed)["changed"]}
            self.assertEqual({"DocumentInfo", "(attributes)"}, changed)

    def test_set_metadata_updates_document_header(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "metadata.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.set_metadata(
                    out, name="Agent Map", author="Agent",
                    description="Upload readiness validation")
                editor.validate(out)
            audited = audit_upload(out)
            self.assertEqual("Agent Map", audited["map_name"])
            self.assertEqual("Agent", audited["author"])
            self.assertEqual("Upload readiness validation", audited["description"])

    def test_map_info_player_slots(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "players.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                before = editor.map_info()
                self.assertEqual(39, before["version"])
                self.assertEqual([3, 1, 2, 2, 4],
                                 [player["control_type"] for player in before["players"]])
                result = editor.set_map_player_slots(3, out, remove_computer_players=True)
                self.assertEqual(5, result["player_count"])
                editor.validate(out)
            with AgentMapEditor(out) as editor:
                players = editor.map_info()["players"]
                self.assertEqual([0, 1, 2, 3, 15],
                                 [player["controller"] for player in players])
                self.assertEqual([3, 1, 1, 1, 4],
                                 [player["control_type"] for player in players])
            changed = {item["name"] for item in diff_maps(SOURCE, out)["changed"]}
            self.assertEqual({"MapInfo", "(attributes)"}, changed)

    def test_create_region_adds_missing_member(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "region.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                self.assertEqual([], editor.regions_list()["regions"])
                result = editor.create_region("Spawn North", "10,20", "5.5", out)
                self.assertEqual("1", result["region_id"])
                editor.validate(out)
                with self.assertRaisesRegex(ValueError, "center"):
                    editor.create_region("Bad", "10", "5", Path(td) / "bad-region.SC2Map")
            with AgentMapEditor(out) as editor:
                region = editor.regions_list()["regions"][0]
                self.assertEqual("Spawn North", region["name"])
                self.assertEqual("circle", region["shape"])
                self.assertEqual({"center": "10,20", "radius": "5.5"}, region["values"])
            diff = diff_maps(SOURCE, out)
            self.assertEqual(["Regions"], diff["added"])
            self.assertEqual({"(attributes)", "(listfile)"},
                             {item["name"] for item in diff["changed"]})

    def test_het_bet_exact_rebuild_matches_clean_map(self):
        """对干净 v4 图，按名字重建 HET/BET 应与原表逐字节相同。"""
        with AgentMapEditor(SOURCE) as editor:
            m = editor.map
            name_to_index = {}
            for name in editor.members:
                index = m._find_named_block(name)
                if index is not None:
                    name_to_index[index] = name
            het_pos = struct.unpack_from('<I', m.raw, 0x3C)[0]
            het_size = struct.unpack_from('<I', m.raw, 0x5C)[0]
            bet_pos = struct.unpack_from('<I', m.raw, 0x34)[0]
            bet_size = struct.unpack_from('<I', m.raw, 0x64)[0]
            original_het = bytes(m.raw[het_pos:het_pos + het_size])
            original_bet = bytes(m.raw[bet_pos:bet_pos + bet_size])
            rebuilt_het = m._build_het_exact(name_to_index)
            rebuilt_bet = m._build_bet_exact(name_to_index, m._bet_template())
            self.assertEqual(original_het, rebuilt_het)
            self.assertEqual(original_bet, rebuilt_bet)
            self.assertIsNone(m.het_lookup_exact("No/Such/Member"))

    def test_reads_encrypted_listfile_from_stormlib_archive(self):
        """StormLib 重打包的 (listfile) 是加密+KEY_V2；读端必须能解。"""
        path = HERE.parent / "build" / "ab" / "peer_bench_2026-12-25" / "work" / "mapeditor_add.SC2Map"
        if not path.is_file():
            self.skipTest("StormLib 基准产物不存在")
        with AgentMapEditor(path) as editor:
            self.assertIn(r"Base.SC2Data\LibBench.galaxy", editor.members)
            self.assertGreater(len(editor.members), 30)
            validation = editor.validate(path, allow_header_md5_mismatch=True)
        self.assertEqual("not-present", validation["attributes"])
        self.assertEqual("mismatch", validation["header_md5"])
        self.assertEqual("ok", validation["unit_data"])

    def test_add_file_appends_block_without_moving_offsets(self):
        """新增成员：新块追加到块区末尾，既有块偏移一律不动。

        2026-12 游戏实测（analysis/gui/ab_probe.py）：块表变长、既有块的 offset
        一字不动时正常进图；一旦改写 HET 计数/插桶就报"无法打开地图"。
        旧方案因此只把新名字写进经典哈希表，HET 原样保留。v1.52 按 SC2Diff 的
        64 位名字哈希重建 HET/BET/经典表（先对干净图验证逐字节相同），新名字
        现在也能从 HET 查到，同时继续保证所有既有块偏移不变。
        """
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "added.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                original = list(editor.map.blocks)
                result = editor.add_file("AgentTest/hello.txt", b"hello agent\n", out)
                self.assertEqual(39, result["block_count"])
                validated = editor.validate(out)
                self.assertEqual("ok", validated["het"])
                self.assertEqual("ok", validated["attributes"])
            with AgentMapEditor(out) as editor:
                self.assertEqual(b"hello agent\n", editor.read("AgentTest/hello.txt"))
                # 精确重建后，新名字在 HET 与经典哈希表里都可定位
                expected = editor.map._find_named_block(r"AgentTest\hello.txt")
                self.assertIsNotNone(expected)
                self.assertEqual(expected, editor.het_lookup("AgentTest/hello.txt"))
                self.assertEqual(39, editor.inspect()["block_count"])
                for index, block in enumerate(original):
                    self.assertEqual(block, editor.map.blocks[index],
                                     f"既有块 {index} 的偏移/大小被改动")
            result = diff_maps(SOURCE, out)
            self.assertEqual(["AgentTest\\hello.txt"], result["added"])
            self.assertEqual({"(attributes)", "(listfile)"},
                             {x["name"] for x in result["changed"]})
            self.assertEqual(34, result["unchanged_count"])

    def test_delete_file_marks_entry_deleted(self):
        """删除 = 经典哈希表打删除标记 + 重建 HET/BET；块表不压缩、偏移不动。"""
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "deleted.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                original = list(editor.map.blocks)
                result = editor.delete_file("BankList.xml", out)
                self.assertEqual(36, result["block_count"])
                editor.validate(out)
            with AgentMapEditor(out) as editor:
                self.assertIsNone(editor.map._find_named_block("BankList.xml"))
                self.assertIsNone(editor.het_lookup("BankList.xml"))
                self.assertNotIn("BankList.xml", editor.members)
                self.assertEqual(36, editor.inspect()["block_count"])
                for index, block in enumerate(original):
                    self.assertEqual(block, editor.map.blocks[index])
            after_delete = Path(td) / "after_delete.SC2Map"
            with AgentMapEditor(out) as editor:
                editor.replace(UNIT_DATA, editor.read(UNIT_DATA), after_delete)
            self.assertTrue(after_delete.is_file())
            result = diff_maps(SOURCE, out)
            self.assertEqual(["BankList.xml"], result["removed"])
            self.assertEqual([], [x["name"] for x in result["changed"]])
            self.assertEqual(35, result["unchanged_count"])

    def test_replace_same_content_preserves_all_members(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "same.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                data = editor.read(UNIT_DATA)
                editor.replace(UNIT_DATA, data, out)
                editor.validate(out)
            result = diff_maps(SOURCE, out)
            self.assertEqual([], result["changed"])
            self.assertEqual([], result["added"])
            self.assertEqual([], result["removed"])
            self.assertEqual(36, result["unchanged_count"])
            self.assertEqual(SOURCE.read_bytes(), out.read_bytes())

    def test_repeated_writes_remain_source_bound(self):
        with tempfile.TemporaryDirectory() as td:
            first = Path(td) / "first.SC2Map"
            second = Path(td) / "second.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                original = editor.read(UNIT_DATA)
                editor.xml_set(UNIT_DATA, "CUnit", first, element_id="FirstAgent", create=True)
                editor.xml_set(UNIT_DATA, "CUnit", second, element_id="SecondAgent", create=True)
                self.assertEqual(original, editor.read(UNIT_DATA))
            with AgentMapEditor(second) as editor:
                ids = {record["id"] for record in editor.catalog_list()["records"]}
                self.assertIn("SecondAgent", ids)
                self.assertNotIn("FirstAgent", ids)

    def test_failed_output_validation_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "existing.SC2Map"
            out.write_bytes(b"existing output")
            with AgentMapEditor(SOURCE) as editor:
                original = editor.read(UNIT_DATA)
                with patch("editor_agent._validate_het", side_effect=ValueError("forced failure")):
                    with self.assertRaisesRegex(ValueError, "forced failure"):
                        editor.replace(UNIT_DATA, original + b"\n", out)
                self.assertEqual(b"existing output", out.read_bytes())
                self.assertEqual(original, editor.read(UNIT_DATA))

    def test_nested_xml_cost_patch(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            out1, out2, out3 = td / "1.SC2Map", td / "2.SC2Map", td / "3.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.xml_set(UNIT_DATA, "CUnit", out1,
                               element_id="FenixTaldarinImmortal", create=True)
            with AgentMapEditor(out1) as editor:
                editor.xml_set(UNIT_DATA, "CostResource", out2, index="Minerals",
                               attributes={"value": "0"}, create=True,
                               parent_tag="CUnit", parent_id="FenixTaldarinImmortal")
            with AgentMapEditor(out2) as editor:
                editor.xml_set(UNIT_DATA, "CostResource", out3, index="Vespene",
                               attributes={"value": "0"}, create=True,
                               parent_tag="CUnit", parent_id="FenixTaldarinImmortal")
            with AgentMapEditor(out3) as editor:
                editor.validate()
                root = ET.fromstring(editor.read(UNIT_DATA))
                unit = root.find("CUnit[@id='FenixTaldarinImmortal']")
                self.assertIsNotNone(unit)
                self.assertEqual({"Minerals", "Vespene"},
                                 {x.get("index") for x in unit.findall("CostResource")})
                self.assertEqual({"0"}, {x.get("value") for x in unit.findall("CostResource")})
            result = diff_maps(SOURCE, out3)
            self.assertEqual({UNIT_DATA, "GameData.version", "(attributes)"},
                             {x["name"] for x in result["changed"]})
            self.assertEqual(33, result["unchanged_count"])

    def test_refuses_source_overwrite(self):
        with AgentMapEditor(SOURCE) as editor:
            with self.assertRaises(ValueError):
                editor.replace(UNIT_DATA, editor.read(UNIT_DATA), SOURCE)

    def test_apply_plan_single_write(self):
        plan = {
            "operations": [
                {"op": "xml_set", "member": UNIT_DATA, "tag": "CUnit",
                 "id": "FenixTaldarinImmortal", "create": True},
                {"op": "xml_set", "member": UNIT_DATA, "tag": "CostResource",
                 "index": "Minerals", "attr": {"value": "0"}, "create": True,
                 "parent": {"tag": "CUnit", "id": "FenixTaldarinImmortal"}},
                {"op": "xml_set", "member": UNIT_DATA, "tag": "CostResource",
                 "index": "Vespene", "attr": {"value": "0"}, "create": True,
                 "parent": {"tag": "CUnit", "id": "FenixTaldarinImmortal"}},
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "planned.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_plan(plan, out)
                self.assertEqual(3, result["operation_count"])
                self.assertEqual(2, len(result["members"]))
                editor.validate()
            with AgentMapEditor(out) as editor:
                root = ET.fromstring(editor.read(UNIT_DATA))
                unit = root.find("CUnit[@id='FenixTaldarinImmortal']")
                self.assertEqual(2, len(unit.findall("CostResource")))
            changed = {x["name"] for x in diff_maps(SOURCE, out)["changed"]}
            self.assertEqual({UNIT_DATA, "GameData.version", "(attributes)"}, changed)

    def test_apply_plan_dry_run_does_not_write(self):
        plan = {"operations": [{"op": "add", "member": "AgentTest/dry.txt", "text": "preview"}]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "dry.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_plan(plan, out, dry_run=True)
            self.assertTrue(result["dry_run"])
            self.assertEqual(1, result["operation_count"])
            self.assertEqual("add", result["members"][0]["action"])
            self.assertEqual("AgentTest\\dry.txt", result["members"][0]["name"])
            self.assertFalse(out.exists())
            plan_path = Path(td) / "plan.json"
            plan_path.write_text(json.dumps(plan), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(HERE / "editor_agent.py"), "apply-plan",
                 str(SOURCE), str(plan_path), str(out), "--dry-run"],
                check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
            self.assertTrue(json.loads(proc.stdout)["dry_run"])
            self.assertFalse(out.exists())

    def test_apply_plan_rejects_duplicate_add(self):
        plan = {"operations": [
            {"op": "add", "member": "AgentTest/duplicate.txt", "text": "first"},
            {"op": "add", "member": "AgentTest\\duplicate.txt", "text": "second"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "duplicate-add.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                with self.assertRaisesRegex(ValueError, "重复新增成员"):
                    editor.apply_plan(plan, out)
                self.assertFalse(out.exists())

    def test_apply_plan_semantic_objects_and_regions(self):
        plan = {"operations": [
            {"op": "place_start_location", "position": "12,13,14", "id": "999999999"},
            {"op": "create_region", "name": "Spawn", "center": "12,13", "radius": "4", "id": "7"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "semantic-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_plan(plan, out)
                self.assertEqual(2, result["operation_count"])
                self.assertEqual([
                    {"kind": "object", "id": "999999999"},
                    {"kind": "region", "id": "7"},
                ], result["semantic_ids"])
                editor.validate(out)
            with AgentMapEditor(out) as editor:
                self.assertEqual("StartLoc", next(
                    item["type"] for item in editor.objects_list()["objects"]
                    if item["id"] == "999999999"))
                self.assertEqual("Spawn", editor.regions_list()["regions"][0]["name"])
            diff = diff_maps(SOURCE, out)
            self.assertEqual(["Regions"], diff["added"])
            self.assertEqual({"Objects", "(attributes)", "(listfile)"},
                             {item["name"] for item in diff["changed"]})

    def test_apply_plan_removes_objects_and_regions(self):
        with tempfile.TemporaryDirectory() as td:
            created = Path(td) / "created.SC2Map"
            removed = Path(td) / "removed.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.apply_plan({"operations": [
                    {"op": "place_start_location", "position": "1,2,3", "id": "999999999"},
                    {"op": "create_region", "name": "Spawn", "center": "1,2", "radius": "3", "id": "7"},
                ]}, created)
            with AgentMapEditor(created) as editor:
                result = editor.apply_plan({"operations": [
                    {"op": "remove_object", "id": "999999999"},
                    {"op": "remove_region", "id": "7"},
                ]}, removed)
                self.assertEqual([
                    {"kind": "object_removed", "id": "999999999"},
                    {"kind": "region_removed", "id": "7"},
                ], result["semantic_ids"])
                editor.validate(removed)
            with AgentMapEditor(removed) as editor:
                self.assertFalse(any(item["id"] == "999999999"
                                     for item in editor.objects_list()["objects"]))
                self.assertEqual([], editor.regions_list()["regions"])

    def test_apply_plan_dependency_add_remove(self):
        dependency = "file:Mods/Agent.SC2Mod"
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "dependency-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_plan({"operations": [
                    {"op": "add_dependency", "dependency": dependency},
                    {"op": "remove_dependency", "dependency": dependency},
                ]}, out)
                self.assertEqual(2, result["operation_count"])
                self.assertEqual([
                    {"kind": "dependency_added", "id": dependency},
                    {"kind": "dependency_removed", "id": dependency},
                ], result["semantic_ids"])
                editor.validate(out)
            with AgentMapEditor(out) as editor:
                self.assertEqual(2, len(editor.document_info()["dependencies"]))

    def test_apply_plan_catalog_clone_remove(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "catalog-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_plan({"operations": [
                    {"op": "clone_record", "source_id": "RoboticsFacility", "new_id": "AgentClone"},
                    {"op": "remove_record", "id": "AgentClone"},
                ]}, out)
                self.assertEqual([
                    {"kind": "record_cloned", "id": "AgentClone"},
                    {"kind": "record_removed", "id": "AgentClone"},
                ], result["semantic_ids"])
                editor.validate(out)
            with AgentMapEditor(out) as editor:
                self.assertNotIn("AgentClone",
                                 [item["id"] for item in editor.catalog_list()["records"]])

    def test_validate_rejects_invalid_costresource_index(self):
        invalid = (r'<Catalog><CUnit id="TestUnit"><CostResource index="Bananas" value="0"/>'
                   r'</CUnit></Catalog>').encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "invalid-catalog.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                with self.assertRaisesRegex(ValueError, "CostResource 索引无效"):
                    editor.replace(UNIT_DATA, invalid, out)
                self.assertFalse(out.exists())

    def test_costresource_default_index_and_duplicate_detection(self):
        default_index = (r'<Catalog><CUnit id="DefaultIndexUnit">'
                         r'<CostResource value="0"/>'
                         r'<CostResource index="Vespene" value="0"/>'
                         r'</CUnit></Catalog>').encode("utf-8")
        duplicate = (r'<Catalog><CUnit id="DuplicateIndexUnit">'
                     r'<CostResource index="Minerals" value="0"/>'
                     r'<CostResource index="0" value="1"/>'
                     r'</CUnit></Catalog>').encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            valid = Path(td) / "default-index.SC2Map"
            invalid = Path(td) / "duplicate-index.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.replace(UNIT_DATA, default_index, valid)
                self.assertEqual("ok", editor.validate(valid)["unit_data"])
                valid_copy = Path(td) / "default-index-copy.SC2Map"
                valid_copy.write_bytes(valid.read_bytes())
                checked = verify_roundtrip(valid, valid_copy,
                                           expect_cost_zero="DefaultIndexUnit")
                self.assertTrue(checked["ok"], checked["issues"])
                self.assertEqual({"Minerals": 0, "Vespene": 0},
                                 checked["cost_check"]["resources"])
                with self.assertRaisesRegex(ValueError, "CostResource 索引重复"):
                    editor.replace(UNIT_DATA, duplicate, invalid)
                self.assertFalse(invalid.exists())

    def test_apply_plan_rejects_invalid_costresource_before_write(self):
        plan = {"operations": [
            {"op": "xml_set", "member": UNIT_DATA, "tag": "CUnit",
             "id": "InvalidAgentUnit", "create": True},
            {"op": "xml_set", "member": UNIT_DATA, "tag": "CostResource",
             "index": "Bananas", "attr": {"value": "0"}, "create": True,
             "parent": {"tag": "CUnit", "id": "InvalidAgentUnit"}},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "invalid-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                with self.assertRaisesRegex(ValueError, "CostResource 索引无效"):
                    editor.apply_plan(plan, out)
                self.assertFalse(out.exists())

    def test_catalog_record_clone_and_remove(self):
        with tempfile.TemporaryDirectory() as td:
            cloned = Path(td) / "cloned-record.SC2Map"
            removed = Path(td) / "removed-record.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                self.assertIn("RoboticsFacility",
                              [item["id"] for item in editor.catalog_list()["records"]])
                editor.clone_catalog_record("RoboticsFacility", "AgentClone", cloned)
                editor.validate(cloned)
            with AgentMapEditor(cloned) as editor:
                root = ET.fromstring(editor.read(UNIT_DATA))
                source = root.find("CUnit[@id='RoboticsFacility']")
                clone = root.find("CUnit[@id='AgentClone']")
                self.assertIsNotNone(clone.find("CommandCard"))
                self.assertEqual(source.find("CommandCard").attrib, clone.find("CommandCard").attrib)
                editor.remove_catalog_record("AgentClone", removed)
                editor.validate(removed)
            with AgentMapEditor(removed) as editor:
                self.assertNotIn("AgentClone",
                                 [item["id"] for item in editor.catalog_list()["records"]])

    def test_trigger_names_round_trip(self):
        member = r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "renamed-trigger.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                self.assertEqual("Melee Initialization", editor.trigger_list()["triggers"][0]["name"])
                result = editor.set_trigger_name("6A9FA13E", "Agent Trigger", out)
                self.assertEqual(["MapScript.galaxy"], result["requires_editor_regeneration"])
                validated = editor.validate(out)
                self.assertEqual("stale", validated["mapscript"])
                self.assertEqual([{
                    "id": "6A9FA13E", "name": "Agent Trigger", "symbol": "gt_AgentTrigger",
                }], validated["mapscript_stale"])
            with AgentMapEditor(out) as editor:
                self.assertEqual("Agent Trigger", editor.trigger_list()["triggers"][0]["name"])
                self.assertTrue(editor.read(member).startswith(b"\xef\xbb\xbf"))
            changed = {item["name"] for item in diff_maps(SOURCE, out)["changed"]}
            self.assertEqual({member, "(attributes)"}, changed)

    def test_trigger_plan_set_name_regenerates_atomically(self):
        plan = {"operations": [{
            "op": "set_name", "element_type": "Trigger", "id": "6A9FA13E",
            "name": "Agent Renamed",
        }]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "renamed-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_trigger_plan(plan, out, regenerate=True)
                self.assertEqual("Agent Renamed",
                                 result["name_updates"]["6A9FA13E"]["name"])
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                self.assertEqual("Agent Renamed", editor.trigger_list()["triggers"][0]["name"])
                self.assertIn(b"gt_AgentRenamed", editor.read("MapScript.galaxy"))

    def test_trigger_search_literal_and_regex(self):
        with AgentMapEditor(SOURCE) as editor:
            literal = editor.trigger_search("MeleeInitResources", limit=5)
            self.assertTrue(literal["matches"])
            self.assertEqual("MapScript.galaxy", literal["matches"][0]["member"])
            regex = editor.trigger_search(r"Init(Map|Libs)", regex=True, limit=3)
            self.assertTrue(any("InitMap" in item["text"] for item in regex["matches"]))
            self.assertLessEqual(len(regex["matches"]), 3)

    def test_trigger_plan_add_variables_and_regenerates(self):
        plan = {"operations": [
            {"op": "add_variable", "id": "A1B2C3D8", "name": "Counter",
             "type": "int", "initial": {"value": "0"}},
            {"op": "add_variable", "id": "11111114", "name": "Local",
             "type": "int", "scope": "local", "owner": "6A9FA13E",
             "initial": {"value": "1"}},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "variable-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_trigger_plan(plan, out, regenerate=True)
                self.assertEqual(["A1B2C3D8", "11111114"], result["variable_ids"])
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                variables = {item["id"]: item for item in editor.trigger_list()["variables"]}
                self.assertEqual("Counter", variables["A1B2C3D8"]["name"])
                self.assertEqual("0", variables["A1B2C3D8"]["initial"]["value"])
                self.assertEqual("Local", variables["11111114"]["name"])
                script = editor.read("MapScript.galaxy")
                self.assertIn(b"int gv_Counter;", script)
                self.assertIn(b"gv_Counter = 0;", script)
                self.assertIn(b"int lv_Local;", script)
                self.assertIn(b"lv_Local = 1;", script)

    def test_trigger_plan_remove_variable_and_regenerates(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "variable-remove-base.SC2Map"
            out = Path(td) / "variable-removed.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.apply_trigger_plan({"operations": [{
                    "op": "add_variable", "id": "A1B2C3D8", "name": "Temp",
                    "type": "int", "initial": {"value": "0"},
                }]}, base, regenerate=True)
            with AgentMapEditor(base) as editor:
                result = editor.apply_trigger_plan({"operations": [{
                    "op": "remove_variable", "id": "A1B2C3D8",
                }]}, out, regenerate=True)
                self.assertEqual(["A1B2C3D8"], result["removed_variable_ids"])
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                self.assertNotIn("A1B2C3D8",
                                 [item["id"] for item in editor.trigger_list()["variables"]])
                self.assertNotIn(b"gv_Temp", editor.read("MapScript.galaxy"))
                self.assertNotIn(b"Variable/Name/A1B2C3D8=",
                                 editor.read(r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"))

    def test_trigger_plan_add_function_and_regenerates(self):
        plan = {"operations": [
            {"op": "add_call", "id": "AABB0001", "library": "Ntve",
             "function_id": "00000097"},
            {"op": "add_parameter", "id": "AABB0002", "call": "AABB0001",
             "library": "Ntve", "parameter_id": "00000488",
             "value": "7", "value_type": "int"},
            {"op": "add_function", "id": "AABB0003", "name": "AgentValue",
             "kind": "Function", "return_type": "int",
             "parameters": [{"id": "AABB0004", "name": "base", "type": "int"}],
             "body": ["AABB0001"]},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "function-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_trigger_plan(plan, out, regenerate=True)
                self.assertEqual(["AABB0003"], result["function_ids"])
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                function = editor.trigger_list()["functions"][0]
                self.assertEqual("AgentValue", function["name"])
                self.assertEqual("int", function["return_type"])
                self.assertEqual(["AABB0004"], [item["id"] for item in function["parameters"]])
                script = editor.read("MapScript.galaxy")
                self.assertIn(b"int gf_AgentValue (int lp_base);", script)
                self.assertIn(b"    return 7;", script)

    def test_trigger_plan_remove_function_and_regenerates(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "function-remove-base.SC2Map"
            out = Path(td) / "function-removed.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.apply_trigger_plan({"operations": [{
                    "op": "add_function", "id": "AABB0003", "name": "TempAction",
                    "kind": "Action",
                    "parameters": [{"id": "AABB0004", "name": "value", "type": "int"}],
                }]}, base, regenerate=True)
            with AgentMapEditor(base) as editor:
                result = editor.apply_trigger_plan({"operations": [{
                    "op": "remove_function", "id": "AABB0003",
                }]}, out, regenerate=True)
                self.assertEqual(["AABB0003"], result["removed_function_ids"])
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                self.assertNotIn("AABB0003",
                                 [item["id"] for item in editor.trigger_list()["functions"]])
                root = ET.fromstring(editor.read("Triggers"))
                self.assertIsNone(root.find("Element[@Type='ParamDef'][@Id='AABB0004']"))
                self.assertNotIn(b"gf_TempAction", editor.read("MapScript.galaxy"))
                self.assertNotIn(b"FunctionDef/Name/AABB0003=",
                                 editor.read(r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"))

    def test_trigger_plan_local_condition_and_custom_library_action(self):
        function_names = {
            "Agent:00000001": "AgentProbeRecord",
            "Agent:00000002": "AgentProbeMark",
        }
        inits = {"Agent": "AgentProbeInit"}
        includes = {"Agent": 'include "AgentProbe"'}
        add_plan = {"operations": [
            {"op": "add_call", "id": "R0A1B2C1", "library": "Ntve",
             "function_id": "00000097"},
            {"op": "add_parameter", "id": "P0A1B2C2", "call": "R0A1B2C1",
             "library": "Ntve", "parameter_id": "00000097",
             "value": "true", "value_type": "bool"},
            {"op": "add_function", "id": "F0A1B2C0", "name": "AgentProbeCond",
             "kind": "Function", "return_type": "bool", "body": ["R0A1B2C1"]},
            {"op": "add_call", "id": "C0DE0001", "function_id": "F0A1B2C0"},
            {"op": "add_ref", "trigger": "6A9FA13E", "call": "C0DE0001",
             "kind": "Condition"},
            {"op": "add_call", "id": "A1B2C001", "library": "Agent",
             "function_id": "00000001"},
            {"op": "add_parameter", "id": "A1B2C002", "call": "A1B2C001",
             "library": "Agent", "parameter_id": "00000001",
             "value": "20261225", "value_type": "int"},
            {"op": "add_ref", "trigger": "6A9FA13E", "call": "A1B2C001",
             "kind": "Action"},
            {"op": "add_call", "id": "A1B2C003", "library": "Agent",
             "function_id": "00000002"},
            {"op": "add_ref", "trigger": "6A9FA13E", "call": "A1B2C003",
             "kind": "Action"},
        ]}
        delete_plan = {"operations": [
            {"op": "remove_ref", "trigger": "6A9FA13E", "call": "C0DE0001",
             "kind": "Condition"},
            {"op": "remove_call", "id": "C0DE0001"},
            {"op": "remove_ref", "trigger": "6A9FA13E", "call": "A1B2C001",
             "kind": "Action"},
            {"op": "remove_call", "id": "A1B2C001"},
            {"op": "remove_call", "id": "R0A1B2C1"},
            {"op": "remove_function", "id": "F0A1B2C0"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            added = Path(td) / "trigger-nodes-added.SC2Map"
            deleted = Path(td) / "trigger-nodes-deleted.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.apply_trigger_plan(
                    add_plan, added, regenerate=True,
                    function_names=function_names,
                    library_inits=inits, library_includes=includes)
                self.assertEqual("ok", editor.validate(added)["mapscript"])
            with AgentMapEditor(added) as editor:
                script = editor.read("MapScript.galaxy")
                self.assertIn(b'include "AgentProbe"', script)
                self.assertIn(b"AgentProbeInit();", script)
                self.assertIn(b"bool gf_AgentProbeCond ();", script)
                self.assertIn(b"if (!(gf_AgentProbeCond())) {", script)
                self.assertIn(b"AgentProbeRecord(20261225);", script)
                self.assertIn(b"AgentProbeMark();", script)
                listing = editor.trigger_list()
                trigger = next(item for item in listing["triggers"]
                               if item["id"] == "6A9FA13E")
                self.assertEqual(["C0DE0001"], trigger["conditions"])
                self.assertIn("A1B2C001", trigger["actions"])
                self.assertIn("A1B2C003", trigger["actions"])
                condition = next(item for item in listing["calls"]
                                 if item["id"] == "C0DE0001")
                self.assertIsNone(condition["library"])
                root = ET.fromstring(editor.read("Triggers"))
                definition = root.find(
                    "Element[@Type='FunctionCall'][@Id='C0DE0001']/FunctionDef")
                self.assertIsNone(definition.get("Library"))
                self.assertEqual("F0A1B2C0", definition.get("Id"))
                editor.apply_trigger_plan(
                    delete_plan, deleted, regenerate=True,
                    function_names=function_names,
                    library_inits=inits, library_includes=includes)
                self.assertEqual("ok", editor.validate(deleted)["mapscript"])
            with AgentMapEditor(deleted) as editor:
                script = editor.read("MapScript.galaxy")
                self.assertNotIn(b"gf_AgentProbeCond", script)
                self.assertNotIn(b"AgentProbeRecord", script)
                self.assertIn(b"AgentProbeMark();", script)
                listing = editor.trigger_list()
                trigger = next(item for item in listing["triggers"]
                               if item["id"] == "6A9FA13E")
                self.assertEqual([], trigger["conditions"])
                self.assertNotIn("A1B2C001", trigger["actions"])
                self.assertIn("A1B2C003", trigger["actions"])
                self.assertNotIn("C0DE0001",
                                 [item["id"] for item in listing["calls"]])
                self.assertNotIn("F0A1B2C0",
                                 [item["id"] for item in listing["functions"]])

    def test_trigger_plan_local_call_requires_existing_function(self):
        plan = {"operations": [
            {"op": "add_call", "id": "BAD00002", "function_id": "DEADBEEF"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bad-local-call.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                with self.assertRaisesRegex(ValueError, "本地 FunctionDef 不存在"):
                    editor.apply_trigger_plan(plan, out)
                self.assertFalse(out.exists())

    def test_trigger_plan_adds_valid_references(self):
        plan = {
            "operations": [
                {"op": "add_call", "id": "ABCDEF01", "library": "Ntve",
                 "function_id": "00000137"},
                {"op": "add_parameter", "id": "1234ABCD", "call": "ABCDEF01",
                 "library": "Ntve", "parameter_id": "B38CA56F",
                 "value": "1", "value_type": "int"},
                {"op": "add_trigger", "id": "DEADBEEF", "events": ["F9159EE0"],
                 "actions": ["ABCDEF01"]},
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "trigger.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_trigger_plan(plan, out)
                self.assertEqual(["MapScript.galaxy"], result["requires_editor_regeneration"])
                validated = editor.validate(out)
                self.assertEqual("unknown", validated["mapscript"])
                self.assertEqual(["DEADBEEF"], validated["mapscript_unchecked"])
            with AgentMapEditor(out) as editor:
                listing = editor.trigger_list()
                self.assertIn("DEADBEEF", [x["id"] for x in listing["triggers"]])
                self.assertIn("ABCDEF01", [x["id"] for x in listing["calls"]])
                call = next(x for x in listing["calls"] if x["id"] == "ABCDEF01")
                self.assertEqual("1234ABCD", call["parameters"][0]["id"])
                self.assertEqual("1", call["parameters"][0]["value"])
                self.assertEqual("int", call["parameters"][0]["value_type"])
                self.assertIn("Parameter", call["children_xml"])
                root = ET.fromstring(editor.read("Triggers"))
                self.assertIsNotNone(root.find("Root/Item[@Id='DEADBEEF']"))
                trigger = root.find("Element[@Type='Trigger'][@Id='DEADBEEF']")
                self.assertEqual("ABCDEF01", trigger.find("Action").get("Id"))
                parameter = root.find("Element[@Type='Param'][@Id='1234ABCD']")
                self.assertEqual("B38CA56F", parameter.find("ParameterDef").get("Id"))
                self.assertEqual("1", parameter.findtext("Value"))
            removed = Path(td) / "trigger-removed.SC2Map"
            with AgentMapEditor(out) as editor:
                editor.apply_trigger_plan({"operations": [
                    {"op": "remove_parameter", "id": "1234ABCD"}]}, removed)
                editor.validate(removed)
            with AgentMapEditor(removed) as editor:
                root = ET.fromstring(editor.read("Triggers"))
                self.assertIsNone(root.find("Element[@Type='Param'][@Id='1234ABCD']"))
                self.assertIsNone(root.find("Element[@Type='FunctionCall'][@Id='ABCDEF01']/Parameter"))
            result = diff_maps(SOURCE, out)
            self.assertEqual({"Triggers", "(attributes)"},
                             {x["name"] for x in result["changed"]})

    def test_apply_plan_trigger_guards(self):
        member = r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"
        invalid = (r'<TriggerData><Root><Item Type="Trigger" Id="AAAAAAAA"/></Root>'
                   r'<Element Type="Trigger" Id="AAAAAAAA">'
                   r'<Action Type="FunctionCall" Id="BBBBBBBB"/>'
                   r'</Element></TriggerData>')
        with tempfile.TemporaryDirectory() as td:
            renamed = Path(td) / "planned-strings.SC2Map"
            invalid_out = Path(td) / "invalid-trigger-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                text = editor.read(member).decode("utf-8-sig")
                result = editor.apply_plan({"operations": [
                    {"op": "replace", "member": member, "text": text},
                ]}, renamed)
                self.assertEqual(["MapScript.galaxy"],
                                 result["requires_editor_regeneration"])
                with self.assertRaisesRegex(ValueError, "Triggers 引用缺失"):
                    editor.apply_plan({"operations": [
                        {"op": "replace", "member": "Triggers", "text": invalid},
                    ]}, invalid_out)
                self.assertFalse(invalid_out.exists())

    def test_validate_rejects_dangling_trigger_parameter(self):
        invalid = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="AAAAAAAA"/></Root>
  <Element Type="Trigger" Id="AAAAAAAA">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000137"/>
    <Parameter Type="Param" Id="CCCCCCCC"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "invalid-triggers.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                with self.assertRaisesRegex(ValueError, "Triggers 引用缺失"):
                    editor.replace("Triggers", invalid, out)
                self.assertFalse(out.exists())

    def test_trigger_plan_resolves_native_names_and_parameter_ids(self):
        plan = {"operations": [
            {"op": "add_call", "id": "ABCDEF01", "function": "Wait"},
            {"op": "add_parameter", "id": "11111111", "call": "ABCDEF01",
             "parameter_index": 0, "value": "2", "value_type": "fixed"},
            {"op": "add_parameter", "id": "22222222", "call": "ABCDEF01",
             "parameter_index": 1, "value": "0", "value_type": "int"},
            {"op": "add_ref", "trigger": "6A9FA13E", "call": "ABCDEF01",
             "kind": "Action"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "native-name.SC2Map"
            regenerated = Path(td) / "native-name-regen.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.apply_trigger_plan(plan, base)
            with AgentMapEditor(base) as editor:
                call = next(item for item in editor.trigger_list()["calls"]
                            if item["id"] == "ABCDEF01")
                self.assertEqual("Wait", call["name"])
                self.assertEqual("native_api", call["name_source"])
                self.assertEqual("00000242", call["function_id"])
                self.assertEqual(["00000419", "00000420"],
                                 [item["parameter_id"] for item in call["parameters"]])
                editor.regenerate_mapscript(regenerated)
                self.assertEqual("ok", editor.validate(regenerated)["mapscript"])
            with AgentMapEditor(regenerated) as editor:
                self.assertIn(b"Wait(2, 0);", editor.read("MapScript.galaxy"))

    def test_regenerate_mapscript_renders_nested_expressions_and_trigger_refs(self):
        fixture = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="6A9FA13E"/></Root>
  <Element Type="Trigger" Id="6A9FA13E">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
    <Action Type="FunctionCall" Id="GGGGGGGG"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000024"/>
    <Parameter Type="Param" Id="CCCCCCCC"/>
  </Element>
  <Element Type="Param" Id="CCCCCCCC">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="00000039"/>
    <FunctionCall Type="FunctionCall" Id="DDDDDDDD"/>
  </Element>
  <Element Type="FunctionCall" Id="DDDDDDDD">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000022"/>
    <Parameter Type="Param" Id="EEEEEEEE"/>
    <Parameter Type="Param" Id="FFFFFFFF"/>
  </Element>
  <Element Type="Param" Id="EEEEEEEE">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="00000034"/>
    <Value>1.0</Value><ValueType Type="fixed"/>
  </Element>
  <Element Type="Param" Id="FFFFFFFF">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="00000035"/>
    <Value>2.0</Value><ValueType Type="fixed"/>
  </Element>
  <Element Type="FunctionCall" Id="GGGGGGGG">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="698FE891"/>
    <Parameter Type="Param" Id="HHHHHHHH"/>
  </Element>
  <Element Type="Param" Id="HHHHHHHH">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="13A87DA8"/>
    <ValueElement Type="Trigger" Id="6A9FA13E"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "expression-base.SC2Map"
            out = Path(td) / "expression-regen.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.replace("Triggers", fixture, base)
            with AgentMapEditor(base) as editor:
                editor.regenerate_mapscript(out)
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy")
                self.assertIn(b"PointGetX(Point(1.0, 2.0));", script)
                self.assertIn(b"TriggerStop(gt_MeleeInitialization);", script)

    def test_regenerate_mapscript_renders_local_and_global_variables(self):
        fixture = r'''<TriggerData>
  <Root>
    <Item Type="Trigger" Id="6A9FA13E"/>
    <Item Type="Variable" Id="A1B2C3D4"/>
  </Root>
  <Element Type="Trigger" Id="6A9FA13E">
    <Variable Type="Variable" Id="11111112"/>
    <Variable Type="Variable" Id="33333333"/>
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
    <Action Type="FunctionCall" Id="55555555"/>
  </Element>
  <Element Type="Variable" Id="11111112">
    <VariableType><Type Value="int"/></VariableType>
    <Value Type="Param" Id="DDDDDDDD"/>
  </Element>
  <Element Type="Param" Id="DDDDDDDD">
    <Value>7</Value><ValueType Type="int"/>
  </Element>
  <Element Type="Variable" Id="33333333">
    <VariableType><Type Value="unit"/></VariableType>
    <Value Type="Param" Id="44444444"/>
  </Element>
  <Element Type="Param" Id="44444444">
    <Preset Type="PresetValue" Library="Ntve" Id="D6EA4D09"/>
  </Element>
  <Element Type="Variable" Id="A1B2C3D4">
    <VariableType><Type Value="int"/></VariableType>
    <Value Type="Param" Id="EEEEEEEE"/>
  </Element>
  <Element Type="Param" Id="EEEEEEEE">
    <Value>3</Value><ValueType Type="int"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000002"/>
    <Parameter Type="Param" Id="CCCCCCCC"/>
  </Element>
  <Element Type="Param" Id="CCCCCCCC">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="00000002"/>
    <Variable Type="Variable" Id="11111112"/>
  </Element>
  <Element Type="FunctionCall" Id="55555555">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="6395B1F2"/>
    <Parameter Type="Param" Id="66666666"/>
  </Element>
  <Element Type="Param" Id="66666666">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="68F925F6"/>
    <Preset Type="PresetValue" Library="Ntve" Id="B84161C7"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        member = r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "variable-base.SC2Map"
            out = Path(td) / "variable-regen.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                strings = editor.read(member).decode("utf-8-sig")
                strings += "\r\nVariable/Name/11111112=local\r\n"
                strings += "Variable/Name/33333333=u\r\n"
                strings += "Variable/Name/A1B2C3D4=global\r\n"
                editor.apply_plan({"operations": [
                    {"op": "replace", "member": "Triggers", "text": fixture.decode("utf-8")},
                    {"op": "replace", "member": member, "text": strings},
                ]}, base)
            with AgentMapEditor(base) as editor:
                editor.regenerate_mapscript(out)
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy")
                self.assertIn(b"int gv_global;", script)
                self.assertIn(b"gv_global = 3;", script)
                self.assertIn(b"int lv_local;", script)
                self.assertIn(b"lv_local = 7;", script)
                self.assertIn(b"IntToString(lv_local);", script)
                self.assertIn(b"unit lv_u;", script)
                self.assertIn(b"lv_u = null;", script)
                self.assertIn(b"PingDestroy(-1);", script)
                self.assertIn(b"    InitGlobals();", script)

    def test_trigger_plan_condition_operations(self):
        plan = {"operations": [
            {"op": "add_call", "id": "CCCC0001", "function": "GameIsCooperative"},
            {"op": "add_trigger", "id": "EEEE0001", "conditions": ["CCCC0001"]},
            {"op": "add_ref", "trigger": "6A9FA13E", "call": "CCCC0001",
             "kind": "Condition"},
            {"op": "clone_call", "id": "CCCC0001", "trigger": "6A9FA13E",
             "kind": "Condition", "new_id": "DDDD0002"},
            {"op": "remove_call", "id": "DDDD0002"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "condition-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.apply_trigger_plan(plan, out)
                editor.validate(out)
            with AgentMapEditor(out) as editor:
                triggers = {item["id"]: item for item in editor.trigger_list()["triggers"]}
                self.assertEqual(["CCCC0001"], triggers["EEEE0001"]["conditions"])
                self.assertEqual(["CCCC0001"], triggers["6A9FA13E"]["conditions"])
                self.assertNotIn("DDDD0002", [item["id"] for item in editor.trigger_list()["calls"]])

    def test_trigger_plan_rejects_nonbool_condition(self):
        plan = {"operations": [
            {"op": "add_call", "id": "BAD00001", "function": "MeleeInitResources"},
            {"op": "add_ref", "trigger": "6A9FA13E", "call": "BAD00001",
             "kind": "Condition"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bad-condition.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                with self.assertRaisesRegex(ValueError, "Condition 返回类型不是 bool"):
                    editor.apply_trigger_plan(plan, out)
                self.assertFalse(out.exists())

    def test_trigger_plan_parameter_expression_variable(self):
        plan = {"operations": [
            {"op": "add_variable", "id": "A1B2C3D8", "name": "Counter",
             "type": "int", "initial": {"value": "0"}},
            {"op": "add_call", "id": "CCCC0001", "function": "IntToString"},
            {"op": "add_parameter", "id": "DDDD0001", "call": "CCCC0001",
             "parameter_index": 0,
             "expression": {"kind": "variable", "id": "A1B2C3D8"}},
            {"op": "add_ref", "trigger": "6A9FA13E", "call": "CCCC0001",
             "kind": "Action"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "parameter-expression.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.apply_trigger_plan(plan, out, regenerate=True)
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                self.assertIn(b"IntToString(gv_Counter);", editor.read("MapScript.galaxy"))

    def test_trigger_plan_clone_call_reuses_native_ids(self):
        fixture = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="AAAAAAAA"/></Root>
  <Element Type="Trigger" Id="AAAAAAAA">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000137"/>
    <Parameter Type="Param" Id="CCCCCCCC"/>
  </Element>
  <Element Type="Param" Id="CCCCCCCC">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="B38CA56F"/>
    <Value>7</Value>
    <ValueId Id="AAAAAAAA"/>
    <ValueType Type="int"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "call-base.SC2Map"
            cloned = Path(td) / "call-cloned.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.replace("Triggers", fixture, base)
            with AgentMapEditor(base) as editor:
                result = editor.apply_trigger_plan({"operations": [{
                    "op": "clone_call", "id": "BBBBBBBB", "trigger": "AAAAAAAA",
                    "kind": "Action", "new_ids": ["10000001", "10000002"],
                }]}, cloned)
                self.assertEqual({"BBBBBBBB": "10000001", "CCCCCCCC": "10000002"},
                                 result["call_id_map"])
                self.assertEqual(["MapScript.galaxy"],
                                 result["requires_editor_regeneration"])
                editor.validate(cloned)
            with AgentMapEditor(cloned) as editor:
                root = ET.fromstring(editor.read("Triggers"))
                trigger = root.find("Element[@Type='Trigger'][@Id='AAAAAAAA']")
                self.assertEqual(["BBBBBBBB", "10000001"],
                                 [ref.get("Id") for ref in trigger.findall("Action")])
                call = root.find("Element[@Type='FunctionCall'][@Id='10000001']")
                self.assertEqual("Ntve", call.find("FunctionDef").get("Library"))
                self.assertEqual("00000137", call.find("FunctionDef").get("Id"))
                self.assertEqual("10000002", call.find("Parameter").get("Id"))
                parameter = root.find("Element[@Type='Param'][@Id='10000002']")
                self.assertEqual("B38CA56F", parameter.find("ParameterDef").get("Id"))
                self.assertEqual("7", parameter.findtext("Value"))
                self.assertEqual("AAAAAAAA", parameter.find("ValueId").get("Id"))

    def test_trigger_plan_remove_call_and_trigger_prune_orphans(self):
        fixture = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="AAAAAAAA"/></Root>
  <Element Type="Trigger" Id="AAAAAAAA">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
    <Action Type="FunctionCall" Id="CCCCCCCC"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000137"/>
    <Parameter Type="Param" Id="DDDDDDDD"/>
  </Element>
  <Element Type="FunctionCall" Id="CCCCCCCC">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000138"/>
    <Parameter Type="Param" Id="DDDDDDDD"/>
  </Element>
  <Element Type="Param" Id="DDDDDDDD">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="B38CA56F"/>
    <Value>7</Value>
    <ValueId Id="AAAAAAAA"/>
    <ValueType Type="int"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "prune-base.SC2Map"
            first = Path(td) / "prune-first.SC2Map"
            second = Path(td) / "prune-second.SC2Map"
            empty = Path(td) / "prune-empty.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.replace("Triggers", fixture, base)
            with AgentMapEditor(base) as editor:
                editor.apply_trigger_plan({"operations": [
                    {"op": "remove_call", "id": "BBBBBBBB"},
                ]}, first)
                editor.validate(first)
            with AgentMapEditor(first) as editor:
                root = ET.fromstring(editor.read("Triggers"))
                ids = {element.get("Id") for element in root.findall("Element")}
                self.assertEqual({"AAAAAAAA", "CCCCCCCC", "DDDDDDDD"}, ids)
                editor.apply_trigger_plan({"operations": [
                    {"op": "remove_call", "id": "CCCCCCCC"},
                ]}, second)
                editor.validate(second)
            with AgentMapEditor(second) as editor:
                root = ET.fromstring(editor.read("Triggers"))
                self.assertEqual({"AAAAAAAA"},
                                 {element.get("Id") for element in root.findall("Element")})
            with AgentMapEditor(base) as editor:
                editor.apply_trigger_plan({"operations": [
                    {"op": "remove_trigger", "id": "AAAAAAAA"},
                ]}, empty)
                editor.validate(empty)
            with AgentMapEditor(empty) as editor:
                root = ET.fromstring(editor.read("Triggers"))
                self.assertEqual([], root.findall("Root/Item"))
                self.assertEqual([], root.findall("Element"))

    def test_regenerate_mapscript_reproduces_source(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "regenerated.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.regenerate_mapscript(out)
                self.assertTrue(result["mapscript_regenerated"])
                self.assertEqual("ok", editor.validate(out)["mapscript"])
                with AgentMapEditor(out) as regenerated:
                    self.assertEqual(editor.read("MapScript.galaxy"),
                                     regenerated.read("MapScript.galaxy"))
            self.assertEqual([], diff_maps(SOURCE, out)["changed"])

    def test_regenerate_mapscript_refuses_custom_script(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "custom-script.SC2Map"
            out = Path(td) / "custom-regen.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.replace("MapScript.galaxy", b"// custom script\n", base)
            with AgentMapEditor(base) as editor:
                with self.assertRaisesRegex(ValueError, "拒绝覆盖自定义"):
                    editor.regenerate_mapscript(out)
                self.assertFalse(out.exists())

    def test_regenerate_mapscript_requires_known_function(self):
        with AgentMapEditor(SOURCE) as source_editor:
            known = {
                f"{item['library']}:{item['function_id']}": item["name"]
                for item in source_editor.trigger_list()["native_functions"] if item["name"]
            }
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "unknown-call.SC2Map"
            out = Path(td) / "unknown-regen.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.apply_trigger_plan({"operations": [
                    {"op": "add_call", "id": "ABCDEF01", "library": "Ntve",
                     "function_id": "00009999"},
                    {"op": "add_ref", "trigger": "6A9FA13E", "call": "ABCDEF01",
                     "kind": "Action"},
                ]}, base)
            with AgentMapEditor(base) as editor:
                with self.assertRaisesRegex(ValueError, "缺少原生函数名映射"):
                    editor.regenerate_mapscript(out)
                self.assertFalse(out.exists())
                editor.regenerate_mapscript(
                    out, function_names={**known, "Ntve:00009999": "AgentNative"})
                self.assertEqual("ok", editor.validate(out)["mapscript"])
                with AgentMapEditor(out) as regenerated:
                    self.assertIn(b"AgentNative();", regenerated.read("MapScript.galaxy"))

    def test_mapscript_generator_serializes_supported_parameters(self):
        fixture = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="AAAAAAAA"/></Root>
  <Element Type="Trigger" Id="AAAAAAAA">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000199"/>
    <Parameter Type="Param" Id="CCCCCCCC"/>
    <Parameter Type="Param" Id="DDDDDDDD"/>
  </Element>
  <Element Type="Param" Id="CCCCCCCC">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="B38CA56F"/>
    <Value>7</Value><ValueType Type="int"/>
  </Element>
  <Element Type="Param" Id="DDDDDDDD">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="B38CA56F"/>
    <Value>Agent</Value><ValueType Type="string"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        generated = generate_mapscript(
            fixture, b"Trigger/Name/AAAAAAAA=Agent Trigger\r\n",
            function_names={"Ntve:00000199": "AgentNative"})
        self.assertIn(b'AgentNative(7, "Agent");', generated)

    def test_mapscript_generator_rejects_signature_mismatch(self):
        fixture = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="AAAAAAAA"/></Root>
  <Element Type="Trigger" Id="AAAAAAAA">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000242"/>
    <Parameter Type="Param" Id="CCCCCCCC"/>
  </Element>
  <Element Type="Param" Id="CCCCCCCC">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="00000419"/>
    <Value>2</Value><ValueType Type="int"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        with self.assertRaisesRegex(ValueError, "参数数量"):
            generate_mapscript(
                fixture, b"Trigger/Name/AAAAAAAA=Agent Trigger\r\n",
                function_names={"Ntve:00000242": "Wait"},
                function_specs={"Ntve:00000242": {
                    "parameters": ["fixed inSecs", "int inTimeType"]}})

    def test_mapscript_generator_resolves_local_preset_values(self):
        fixture = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="AAAAAAAA"/></Root>
  <Element Type="Trigger" Id="AAAAAAAA">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="6395B1F2"/>
    <Parameter Type="Param" Id="CCCCCCCC"/>
  </Element>
  <Element Type="Param" Id="CCCCCCCC">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="68F925F6"/>
    <Preset Type="PresetValue" Id="A1B2C3D5"/>
  </Element>
  <Element Type="Preset" Id="A1B2C3D6">
    <Identifier>LocalIndexes</Identifier>
    <BaseType Value="int"/>
    <Item Type="PresetValue" Id="A1B2C3D5"/>
  </Element>
  <Element Type="PresetValue" Id="A1B2C3D5">
    <Identifier>All</Identifier><Value>-1</Value>
  </Element>
</TriggerData>'''.encode("utf-8")
        generated = generate_mapscript(
            fixture, b"Trigger/Name/AAAAAAAA=Agent Trigger\r\n",
            function_names={"Ntve:6395B1F2": "PingDestroy"},
            function_specs={"Ntve:6395B1F2": {"parameters": ["int p"]}})
        self.assertIn(b"PingDestroy(-1);", generated)

    def test_mapscript_generator_renders_local_custom_function(self):
        fixture = r'''<TriggerData>
  <Root>
    <Item Type="FunctionDef" Id="A1B2C3D7"/>
    <Item Type="Trigger" Id="6A9FA13E"/>
  </Root>
  <Element Type="FunctionDef" Id="A1B2C3D7">
    <Identifier>AgentAction</Identifier><FlagAction/>
    <Parameter Type="ParamDef" Id="11111113"/>
    <Variable Type="Variable" Id="22222222"/>
    <FunctionCall Type="FunctionCall" Id="CCCCCCCC"/>
    <FunctionCall Type="FunctionCall" Id="77777777"/>
  </Element>
  <Element Type="Variable" Id="22222222">
    <VariableType><Type Value="int"/></VariableType>
    <Value Type="Param" Id="33333333"/>
  </Element>
  <Element Type="Param" Id="33333333">
    <Value>5</Value><ValueType Type="int"/>
  </Element>
  <Element Type="ParamDef" Id="11111113">
    <Identifier>value</Identifier>
    <ParameterType><Type Value="int"/></ParameterType>
  </Element>
  <Element Type="FunctionCall" Id="CCCCCCCC">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000002"/>
    <Parameter Type="Param" Id="DDDDDDDD"/>
  </Element>
  <Element Type="Param" Id="DDDDDDDD">
    <ParameterDef Type="ParamDef" Id="11111113"/>
    <Parameter Type="ParamDef" Id="11111113"/>
  </Element>
  <Element Type="FunctionCall" Id="77777777">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000002"/>
    <Parameter Type="Param" Id="88888888"/>
  </Element>
  <Element Type="Param" Id="88888888">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="00000002"/>
    <Variable Type="Variable" Id="22222222"/>
  </Element>
  <Element Type="Trigger" Id="6A9FA13E">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Id="A1B2C3D7"/>
    <Parameter Type="Param" Id="EEEEEEEE"/>
  </Element>
  <Element Type="Param" Id="EEEEEEEE">
    <ParameterDef Type="ParamDef" Id="11111113"/>
    <Value>3</Value><ValueType Type="int"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        generated = generate_mapscript(
            fixture, (b"Trigger/Name/6A9FA13E=Melee Initialization\r\n"
                      b"Variable/Name/22222222=bonus\r\n"),
            function_names={"Ntve:00000002": "IntToString"},
            function_specs={"Ntve:00000002": {
                "parameters": ["int x"], "return_type": "string"}})
        self.assertIn(b"void gf_AgentAction (int lp_value);", generated)
        self.assertIn(b"void gf_AgentAction (int lp_value) {", generated)
        self.assertIn(b"    int lv_bonus;", generated)
        self.assertIn(b"    lv_bonus = 5;", generated)
        self.assertIn(b"    IntToString(lp_value);", generated)
        self.assertIn(b"    IntToString(lv_bonus);", generated)
        self.assertIn(b"    gf_AgentAction(3);", generated)

    def test_mapscript_generator_renders_nonvoid_function_return(self):
        fixture = r'''<TriggerData>
  <Root>
    <Item Type="FunctionDef" Id="A1B2C3D7"/>
    <Item Type="Trigger" Id="6A9FA13E"/>
  </Root>
  <Element Type="FunctionDef" Id="A1B2C3D7">
    <Identifier>AgentValue</Identifier><FlagCall/>
    <ReturnType><Type Value="int"/></ReturnType>
    <FunctionCall Type="FunctionCall" Id="CCCCCCCC"/>
  </Element>
  <Element Type="FunctionCall" Id="CCCCCCCC">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000097"/>
    <Parameter Type="Param" Id="DDDDDDDD"/>
  </Element>
  <Element Type="Param" Id="DDDDDDDD">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="00000488"/>
    <Value>7</Value><ValueType Type="int"/>
  </Element>
  <Element Type="Trigger" Id="6A9FA13E">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000002"/>
    <Parameter Type="Param" Id="EEEEEEEE"/>
  </Element>
  <Element Type="Param" Id="EEEEEEEE">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="00000002"/>
    <FunctionCall Type="FunctionCall" Id="FFFFFFFF"/>
  </Element>
  <Element Type="FunctionCall" Id="FFFFFFFF">
    <FunctionDef Type="FunctionDef" Id="A1B2C3D7"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        generated = generate_mapscript(
            fixture, b"Trigger/Name/6A9FA13E=Melee Initialization\r\n",
            function_names={"Ntve:00000002": "IntToString"},
            function_specs={"Ntve:00000002": {
                "parameters": ["int x"], "return_type": "string"}})
        self.assertIn(b"int gf_AgentValue ();", generated)
        self.assertIn(b"int gf_AgentValue () {", generated)
        self.assertIn(b"    return 7;", generated)
        self.assertIn(b"    IntToString(gf_AgentValue());", generated)

    def test_mapscript_generator_renders_trigger_conditions(self):
        fixture = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="6A9FA13E"/></Root>
  <Element Type="Trigger" Id="6A9FA13E">
    <Condition Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="4DC37831"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        generated = generate_mapscript(
            fixture, b"Trigger/Name/6A9FA13E=Melee Initialization\r\n",
            function_names={"Ntve:4DC37831": "GameIsCooperative"},
            function_specs={"Ntve:4DC37831": {
                "parameters": [], "return_type": "bool"}})
        self.assertIn(b"    // Conditions\r\n    if (testConds) {", generated)
        self.assertIn(b"        if (!(GameIsCooperative())) {", generated)
        self.assertIn(b"            return false;", generated)

    def test_mapscript_generator_accepts_explicit_library_map(self):
        fixture = r'''<TriggerData>
  <Root><Item Type="Trigger" Id="AAAAAAAA"/></Root>
  <Element Type="Trigger" Id="AAAAAAAA">
    <Action Type="FunctionCall" Id="BBBBBBBB"/>
  </Element>
  <Element Type="FunctionCall" Id="BBBBBBBB">
    <FunctionDef Type="FunctionDef" Library="TestLib" Id="00000001"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        generated = generate_mapscript(
            fixture, b"Trigger/Name/AAAAAAAA=Agent Trigger\r\n",
            function_names={"TestLib:00000001": "AgentAction"},
            library_inits={"TestLib": "libTestLib_InitLib"},
            library_includes={"TestLib": 'include "TriggerLibs/TestLib"'})
        self.assertIn(b'include "TriggerLibs/TestLib"', generated)
        self.assertIn(b"libTestLib_InitLib();", generated)
        self.assertIn(b"AgentAction();", generated)

    def test_trigger_plan_regenerates_mapscript_atomically(self):
        plan = {"operations": [{
            "op": "clone_call", "id": "EE0C475B", "trigger": "6A9FA13E",
            "kind": "Action", "new_id": "AAAAAAAA",
        }]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "atomic-trigger-regen.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = editor.apply_trigger_plan(plan, out, regenerate=True)
                self.assertTrue(result["mapscript_regenerated"])
                self.assertNotIn("requires_editor_regeneration", result)
                self.assertEqual("ok", editor.validate(out)["mapscript"])
            with AgentMapEditor(out) as editor:
                self.assertEqual(2, editor.read("MapScript.galaxy").count(b"MeleeInitResources();"))
            changed = {item["name"] for item in diff_maps(SOURCE, out)["changed"]}
            self.assertEqual({"Triggers", "MapScript.galaxy", "(attributes)"}, changed)

    def test_cli_trigger_plan_regenerates_mapscript(self):
        with AgentMapEditor(SOURCE) as source_editor:
            known = {
                f"{item['library']}:{item['function_id']}": item["name"]
                for item in source_editor.trigger_list()["native_functions"] if item["name"]
            }
        with tempfile.TemporaryDirectory() as td:
            plan_path = Path(td) / "plan.json"
            map_path = Path(td) / "functions.json"
            out = Path(td) / "cli-atomic-regen.SC2Map"
            plan_path.write_text(json.dumps({"operations": [{
                "op": "clone_call", "id": "EE0C475B", "trigger": "6A9FA13E",
                "kind": "Action", "new_id": "AAAAAAAA",
            }]}), encoding="utf-8")
            map_path.write_text(json.dumps(known), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(HERE / "editor_agent.py"), "trigger-plan",
                 str(SOURCE), str(plan_path), str(out), "--regenerate",
                 "--function-map", str(map_path), "--json"],
                check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
            result = json.loads(proc.stdout)
            self.assertTrue(result["mapscript_regenerated"])
            with AgentMapEditor(out) as editor:
                self.assertEqual("ok", editor.validate()["mapscript"])

    def test_cli_regenerate_mapscript(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "cli-regenerated.SC2Map"
            proc = subprocess.run(
                [sys.executable, str(HERE / "editor_agent.py"), "regenerate-mapscript",
                 str(SOURCE), str(out), "--json"],
                check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
            result = json.loads(proc.stdout)
            self.assertTrue(result["mapscript_regenerated"])
            with AgentMapEditor(out) as editor:
                self.assertEqual("ok", editor.validate()["mapscript"])

    def test_trigger_subgraph_clone_and_delete_preserves_shared_nodes(self):
        fixture = r'''<TriggerData>
  <Root>
    <Item Type="Category" Id="AAAAAAAA"/>
  </Root>
  <Element Type="Category" Id="AAAAAAAA">
    <Item Type="Trigger" Id="BBBBBBBB"/>
    <Item Type="Trigger" Id="99999999"/>
  </Element>
  <Element Type="Trigger" Id="BBBBBBBB">
    <Event Type="FunctionCall" Id="CCCCCCCC"/>
    <Action Type="FunctionCall" Id="DDDDDDDD"/>
  </Element>
  <Element Type="Trigger" Id="99999999">
    <Action Type="FunctionCall" Id="DDDDDDDD"/>
  </Element>
  <Element Type="FunctionCall" Id="CCCCCCCC">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="18377668"/>
    <Parameter Type="Param" Id="EEEEEEEE"/>
  </Element>
  <Element Type="FunctionCall" Id="DDDDDDDD">
    <FunctionDef Type="FunctionDef" Library="Ntve" Id="00000137"/>
    <Parameter Type="Param" Id="EEEEEEEE"/>
  </Element>
  <Element Type="Param" Id="EEEEEEEE">
    <ParameterDef Type="ParamDef" Library="Ntve" Id="B38CA56F"/>
    <Value>1</Value>
    <ValueId Id="BBBBBBBB"/>
    <ValueType Type="int"/>
  </Element>
</TriggerData>'''.encode("utf-8")
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "graph-base.SC2Map"
            cloned = Path(td) / "graph-cloned.SC2Map"
            restored = Path(td) / "graph-restored.SC2Map"
            shared = Path(td) / "graph-shared.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.replace("Triggers", fixture, base)
            with AgentMapEditor(base) as editor:
                result = editor.apply_trigger_plan({"operations": [{
                    "op": "clone_subgraph", "id": "BBBBBBBB", "parent": "AAAAAAAA",
                    "new_ids": ["10000001", "10000002", "10000003", "10000004"],
                }]}, cloned)
                self.assertEqual({
                    "BBBBBBBB": "10000001", "CCCCCCCC": "10000002",
                    "DDDDDDDD": "10000003", "EEEEEEEE": "10000004",
                }, result["trigger_id_map"])
                editor.validate(cloned)
            with AgentMapEditor(cloned) as editor:
                root = ET.fromstring(editor.read("Triggers"))
                category = root.find("Element[@Type='Category'][@Id='AAAAAAAA']")
                self.assertEqual(["BBBBBBBB", "10000001", "99999999"],
                                 [item.get("Id") for item in category.findall("Item")])
                trigger = root.find("Element[@Type='Trigger'][@Id='10000001']")
                self.assertEqual("10000002", trigger.find("Event").get("Id"))
                self.assertEqual("10000003", trigger.find("Action").get("Id"))
                parameter = root.find("Element[@Type='Param'][@Id='10000004']")
                self.assertEqual("BBBBBBBB", parameter.find("ValueId").get("Id"))
                result = editor.apply_trigger_plan({"operations": [{
                    "op": "delete_subgraph", "id": "10000001", "parent": "AAAAAAAA",
                }]}, restored)
                self.assertEqual(["10000001", "10000002", "10000003", "10000004"],
                                 result["removed_trigger_ids"])
                editor.validate(restored)
            with AgentMapEditor(restored) as editor:
                result = editor.apply_trigger_plan({"operations": [{
                    "op": "delete_subgraph", "id": "BBBBBBBB", "parent": "AAAAAAAA",
                }]}, shared)
                self.assertEqual(["BBBBBBBB", "CCCCCCCC"], result["removed_trigger_ids"])
                editor.validate(shared)
            with AgentMapEditor(shared) as editor:
                root = ET.fromstring(editor.read("Triggers"))
                self.assertIsNotNone(root.find("Element[@Type='FunctionCall'][@Id='DDDDDDDD']"))
                self.assertIsNotNone(root.find("Element[@Type='Param'][@Id='EEEEEEEE']"))
                self.assertIsNone(root.find("Element[@Type='Trigger'][@Id='BBBBBBBB']"))
                self.assertIsNotNone(root.find("Element[@Type='Trigger'][@Id='99999999']"))

    def test_cli_het_lookup(self):
        with AgentMapEditor(SOURCE) as editor:
            expected = editor.het_lookup("MapInfo")
        proc = subprocess.run(
            [sys.executable, str(HERE / "editor_agent.py"), "het-lookup",
             str(SOURCE), "MapInfo", "--json"],
            check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
        result = json.loads(proc.stdout)
        self.assertEqual("MapInfo", result["member"])
        self.assertEqual(expected, result["block"])
        missing = subprocess.run(
            [sys.executable, str(HERE / "editor_agent.py"), "het-lookup",
             str(SOURCE), "No/Such/Member", "--json"],
            check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
        self.assertIsNone(json.loads(missing.stdout)["block"])

    def test_cli_apply_plan_add_file(self):
        with tempfile.TemporaryDirectory() as td:
            plan_path = Path(td) / "plan.json"
            out = Path(td) / "cli-plan.SC2Map"
            plan_path.write_text(json.dumps({"operations": [
                {"op": "add", "member": "AgentTest/cli.txt", "text": "hello cli\n"},
            ]}), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(HERE / "editor_agent.py"), "apply-plan",
                 str(SOURCE), str(plan_path), str(out), "--json"],
                check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
            result = json.loads(proc.stdout)
            self.assertEqual(1, result["operation_count"])
            self.assertEqual(39, result["block_count"])
            with AgentMapEditor(out) as editor:
                self.assertEqual(b"hello cli\n", editor.read("AgentTest/cli.txt"))
                editor.validate()

    def test_cli_read_refuses_source_overwrite(self):
        proc = subprocess.run(
            [sys.executable, str(HERE / "editor_agent.py"), "read", str(SOURCE),
             "MapInfo", "--output", str(SOURCE)],
            capture_output=True, text=True, encoding="utf-8", env=_python_env())
        self.assertNotEqual(0, proc.returncode)
        error = json.loads(proc.stderr)
        self.assertEqual("ValueError", error["error"])
        self.assertIn("输出不能覆盖源图", error["message"])

    def test_upload_audit_blocks_local_mod_dependency(self):
        blocked = audit_upload(SOURCE)
        self.assertFalse(blocked["ready"])
        self.assertTrue(blocked["local_dependencies"])
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "uploadable.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.remove_dependency(r"file:Mods\alliedcommanders.sc2mod", out)
            ready = audit_upload(out)
            self.assertTrue(ready["ready"], ready["blockers"])
            self.assertEqual([], ready["local_dependencies"])
            self.assertEqual("Just Another StarCraft II Map", ready["map_name"])
            self.assertEqual(1, len(ready["header_dependencies"]))

    def test_upload_audit_can_include_real_editor_open_check(self):
        with patch("editor_agent.verify_editor_open", return_value={"ok": True}) as check:
            result = audit_upload(FINAL8, verify_editor_open_map=True, timeout=12)
        self.assertTrue(result["ready"])
        self.assertTrue(result["editor_open_check"]["ok"])
        check.assert_called_once()
        self.assertEqual(12, check.call_args.kwargs["timeout"])
        with patch("editor_agent.verify_editor_open", return_value={"ok": False}):
            failed = audit_upload(FINAL8, verify_editor_open_map=True)
        self.assertFalse(failed["ready"])
        self.assertIn("真实 SC2Editor 打开验证失败", failed["blockers"])

    def test_finalize_map_requires_upload_audit(self):
        with tempfile.TemporaryDirectory() as td:
            blocked = Path(td) / "blocked.SC2Map"
            with self.assertRaisesRegex(ValueError, "上传审计未通过"):
                finalize_map(SOURCE, blocked)
            self.assertFalse(blocked.exists())
            prepared = Path(td) / "prepared.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.remove_dependency(r"file:Mods\alliedcommanders.sc2mod", prepared)
            output = Path(td) / "release" / "AgentMap.SC2Map"
            result = finalize_map(prepared, output)
            self.assertTrue(result["upload_audit"]["ready"])
            self.assertEqual(prepared.read_bytes(), output.read_bytes())

    def test_finalize_map_can_require_real_editor_open(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "verified.SC2Map"
            with patch("editor_agent.verify_editor_open", return_value={"ok": True}) as check:
                result = finalize_map(FINAL8, out, verify_editor_open_map=True, timeout=9)
            self.assertTrue(result["upload_audit"]["editor_open_check"]["ok"])
            self.assertEqual(9, check.call_args.kwargs["timeout"])
            self.assertEqual(FINAL8.read_bytes(), out.read_bytes())
            failed = Path(td) / "failed.SC2Map"
            with patch("editor_agent.verify_editor_open", return_value={"ok": False}):
                with self.assertRaisesRegex(ValueError, "真实 SC2Editor 打开验证失败"):
                    finalize_map(FINAL8, failed, verify_editor_open_map=True)
            self.assertFalse(failed.exists())

    def test_launch_test_map_uses_switcher_environment(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            support = root / "Support64"
            support.mkdir()
            switcher = support / "SC2Switcher_x64.exe"
            switcher.write_bytes(b"test")
            with patch("editor_agent.subprocess.Popen") as popen:
                popen.return_value.pid = 4321
                result = launch_test_map(
                    SOURCE, game_root=root, test_name="UnitTest.SC2Map",
                    displaymode=0, windowed=True, melee_mod="Liberty",
                    difficulty=0, speed=1)
            test_map = root / "Maps" / "Test" / "UnitTest.SC2Map"
            self.assertEqual(SOURCE.read_bytes(), test_map.read_bytes())
            self.assertEqual(4321, result["pid"])
            args, kwargs = popen.call_args
            self.assertEqual(str(switcher), args[0][0])
            self.assertIn("Test\\UnitTest.SC2Map", args[0])
            self.assertIn("-windowed", args[0])
            self.assertEqual("Liberty", args[0][args[0].index("-meleeMod") + 1])
            self.assertEqual("0", args[0][args[0].index("-difficulty") + 1])
            self.assertEqual("1", args[0][args[0].index("-speed") + 1])
            self.assertEqual(str(root / "Maps"), kwargs["cwd"])
            self.assertTrue(kwargs["env"]["PATH"].startswith(str(support)))

    def test_editor_capabilities_are_machine_readable(self):
        capabilities = editor_capabilities()
        self.assertEqual(1, capabilities["schema_version"])
        self.assertIn("configure-unit-production", capabilities["operations"])
        self.assertIn("verify-editor-open", capabilities["operations"])
        self.assertTrue(capabilities["guarantees"]["atomic_multi_member_write"])
        self.assertTrue(capabilities["guarantees"]["plan_dry_run"])
        self.assertTrue(capabilities["guarantees"]["editor_open_gate"])
        self.assertEqual("requires-login", capabilities["limitations"]["battle_net_publish"])
        parser = build_parser()
        commands = set(next(action for action in parser._actions
                            if isinstance(getattr(action, "choices", None), dict)).choices)
        self.assertEqual(commands, set(capabilities["operations"]))
        proc = subprocess.run(
            [sys.executable, str(HERE / "editor_agent.py"), "capabilities"],
            check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
        self.assertEqual(capabilities, json.loads(proc.stdout))

    def test_verify_editor_open_parser_and_missing_executable(self):
        args = build_parser().parse_args(["verify-editor-open", str(SOURCE), "--timeout", "12"])
        self.assertEqual("verify-editor-open", args.command)
        self.assertEqual(12.0, args.timeout)
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FileNotFoundError):
                verify_editor_open(SOURCE, editor_path=Path(td) / "missing.exe")

    def test_cli_validate_json(self):
        proc = subprocess.run(
            [sys.executable, str(HERE / "editor_agent.py"), "validate", str(SOURCE), "--json"],
            check=True, capture_output=True, text=True, encoding="utf-8", env=_python_env())
        result = json.loads(proc.stdout)
        self.assertEqual("ok", result["attributes"])
        self.assertEqual("ok", result["bet"])


class VisualEditorTests(unittest.TestCase):
    """交互式 Web 编辑器：会话/历史/地形/对象/保存。"""

    def test_session_terrain_object_history_and_save(self):
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            info = session.info()
            self.assertEqual(129, info["terrain"]["width"])
            self.assertEqual(16641, len(info["grid"]["heights"]))
            self.assertEqual(len(session.preview_bytes()), len(session.preview_bytes()))
            edited = session.edit_terrain({
                "op": "height", "x": 40, "y": 40, "radius": 2, "delta": 0.25})
            self.assertEqual("高度 +0.25 @ 40,40", edited["history"]["entries"][-1]["label"])
            self.assertGreater(edited["grid"]["heights"][40 * 129 + 40], 8.0)
            undone = session.undo()
            self.assertEqual(0, undone["history"]["index"])
            self.assertFalse(undone["history"]["canUndo"])
            redone = session.redo()
            self.assertEqual(1, redone["history"]["index"])
            self.assertEqual("高度 +0.25 @ 40,40", redone["history"]["entries"][1]["label"])
            placed = session.edit_object({
                "action": "place", "kind": "ObjectUnit", "type": "Marine",
                "x": 50, "y": 50, "z": 0, "player": 1})
            object_id = placed["objects"][-1]["id"]
            self.assertEqual("放置 Marine @ 50,50", placed["history"]["entries"][-1]["label"])
            deleted = session.edit_object({"action": "delete", "id": object_id})
            self.assertNotIn(object_id, [item["id"] for item in deleted["objects"]])
            with tempfile.TemporaryDirectory() as td:
                out = Path(td) / "visual.SC2Map"
                saved = session.save_as(out)
                self.assertTrue(out.is_file())
                self.assertEqual("ok", saved["validation"]["header_md5"])
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_http_health_info_and_preview(self):
        import urllib.request
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        visual_editor.STORE.session = session
        server = visual_editor.ThreadingHTTPServer(("127.0.0.1", 0), visual_editor.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with urllib.request.urlopen(base + "/api/health") as response:
                self.assertTrue(json.loads(response.read().decode("utf-8"))["ok"])
            with urllib.request.urlopen(base + "/api/info") as response:
                info = json.loads(response.read().decode("utf-8"))
                self.assertEqual(session.id, info["session"])
            with urllib.request.urlopen(base + "/api/preview.png") as response:
                self.assertEqual(b"\x89PNG", response.read(4))
        finally:
            server.shutdown()
            server.server_close()
            shutil.rmtree(session.workdir, ignore_errors=True)
            visual_editor.STORE.session = None

    def test_job_manager_parses_verify_output(self):
        import time
        from types import SimpleNamespace
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            with patch.object(visual_editor.subprocess, "run",
                              return_value=SimpleNamespace(
                                  returncode=0, stdout='diagnostic\n{"passed": true, "verdict": "已进图"}',
                                  stderr="")):
                job = visual_editor.JOBS.start_verify(
                    session, {"bank": "X", "acceptance": {"mode": "basic"}})
                for _ in range(100):
                    current = visual_editor.JOBS.get(job["id"])
                    if current["status"] != "running":
                        break
                    time.sleep(0.02)
            self.assertEqual("passed", current["status"])
            self.assertTrue(current["result"]["passed"])
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_trigger_action_with_parameters_and_condition(self):
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            trigger_id = session.info()["triggers"][0]["id"]
            self.assertTrue(any(item["name"] == "Wait"
                                for item in visual_editor.VisualEditorSession.native_search("Wait", "action")))
            added = session.trigger_action({
                "action": "add", "trigger": trigger_id, "kind": "Action",
                "function": "Wait", "parameters": ["1.0", "1"]})
            self.assertEqual(5, len(added["triggers"][0]["actions"]))
            self.assertIn("Wait", added["triggers"][0]["actionNames"])
            call_id = added["triggers"][0]["actions"][-1]
            session.trigger_action({"action": "remove", "trigger": trigger_id,
                                    "kind": "Action", "call": call_id})
            condition = session.trigger_action({
                "action": "add", "trigger": trigger_id, "kind": "Condition",
                "function": "GameIsCooperative", "parameters": []})
            self.assertEqual(1, len(condition["triggers"][0]["conditions"]))
            self.assertIn("GameIsCooperative", condition["triggers"][0]["conditionNames"])
            condition_id = condition["triggers"][0]["conditions"][-1]
            removed = session.trigger_action({
                "action": "remove", "trigger": trigger_id, "kind": "Condition",
                "call": condition_id})
            self.assertEqual(0, len(removed["triggers"][0]["conditions"]))
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_trigger_action_add_and_remove(self):
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            trigger_id = session.info()["triggers"][0]["id"]
            self.assertIn("MeleeInitResources", visual_editor.VisualEditorSession.native_actions())
            added = session.trigger_action({
                "action": "add", "trigger": trigger_id, "function": "MeleeInitResources"})
            actions = added["triggers"][0]["actions"]
            self.assertEqual(5, len(actions))
            call_id = actions[-1]
            removed = session.trigger_action({
                "action": "remove", "trigger": trigger_id, "call": call_id})
            self.assertEqual(4, len(removed["triggers"][0]["actions"]))
            self.assertIn("添加触发器动作", added["history"]["entries"][-1]["label"])
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_trigger_graph_crud_variables_and_functions(self):
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            events = visual_editor.VisualEditorSession.native_search(
                "TriggerAddEventMapInit", "event")
            self.assertTrue(any(item["name"] == "TriggerAddEventMapInit" for item in events))
            self.assertFalse(any(item["name"] == "TriggerAddEventMapInit"
                                 for item in visual_editor.VisualEditorSession.native_search(
                                     "TriggerAddEventMapInit", "action")))
            info = session.trigger_action({
                "action": "add_trigger", "name": "Agent Wave Trigger",
                "event": "TriggerAddEventMapInit"})
            created = next(t for t in info["triggers"] if t["name"] == "Agent Wave Trigger")
            self.assertEqual(["TriggerAddEventMapInit"], created["eventNames"])
            self.assertIn("新建触发器 Agent Wave Trigger",
                          info["history"]["entries"][-1]["label"])
            trigger_id = created["id"]
            info = session.trigger_action({
                "action": "rename_trigger", "trigger": trigger_id,
                "name": "Agent Renamed Trigger"})
            self.assertEqual("Agent Renamed Trigger",
                             next(t for t in info["triggers"]
                                  if t["id"] == trigger_id)["name"])
            info = session.trigger_action({
                "action": "add_variable", "name": "Counter", "type": "int",
                "scope": "global", "initial": "0"})
            counter = next(v for v in info["triggerVariables"] if v["name"] == "Counter")
            self.assertEqual("global", counter["scope"])
            self.assertEqual("0", counter["initial"]["value"])
            info = session.trigger_action({
                "action": "add_variable", "name": "LocalFlag", "type": "bool",
                "scope": "local", "owner": trigger_id, "initial": "true"})
            local = next(v for v in info["triggerVariables"] if v["name"] == "LocalFlag")
            self.assertEqual("local", local["scope"])
            self.assertEqual(trigger_id, local["owner"])
            info = session.trigger_action({
                "action": "add_function", "name": "AgentHeal", "kind": "Action",
                "parameters": [{"name": "amount", "type": "int"}]})
            heal = next(f for f in info["triggerFunctions"] if f["name"] == "AgentHeal")
            self.assertEqual("Action", heal["kind"])
            self.assertEqual("void", heal["return_type"])
            before = len(next(t for t in info["triggers"]
                              if t["id"] == trigger_id)["actions"])
            info = session.trigger_action({
                "action": "add", "trigger": trigger_id, "kind": "Action",
                "source": "custom", "function": "AgentHeal", "parameters": [""],
                "parameterExpressions": [{"kind": "variable", "id": counter["id"]}]})
            trigger = next(t for t in info["triggers"] if t["id"] == trigger_id)
            self.assertEqual(before + 1, len(trigger["actions"]))
            call_id = trigger["actions"][-1]
            call = next(c for c in info["triggerCalls"] if c["id"] == call_id)
            self.assertIsNone(call["library"])
            self.assertEqual(heal["id"], call["function_id"])
            self.assertEqual({"kind": "variable", "id": counter["id"]},
                             call["parameters"][0]["expression"])
            with AgentMapEditor(session.current) as editor:
                self.assertEqual("ok", editor.validate(session.current)["mapscript"])
                script = editor.read("MapScript.galaxy")
                self.assertIn(b"AgentHeal(gv_Counter);", script)
                self.assertIn(b"gt_AgentRenamedTrigger", script)
            info = session.trigger_action({
                "action": "add_function", "name": "AgentReady", "kind": "Function",
                "return_type": "bool", "return_value": "true"})
            ready = next(f for f in info["triggerFunctions"] if f["name"] == "AgentReady")
            self.assertEqual("bool", ready["return_type"])
            info = session.trigger_action({
                "action": "add", "trigger": trigger_id, "kind": "Condition",
                "source": "custom", "function": "AgentReady", "parameters": []})
            trigger = next(t for t in info["triggers"] if t["id"] == trigger_id)
            self.assertIn("AgentReady", trigger["conditionNames"])
            with AgentMapEditor(session.current) as editor:
                self.assertEqual("ok", editor.validate(session.current)["mapscript"])
                self.assertIn(b"bool gf_AgentReady", editor.read("MapScript.galaxy"))
            action_call = next(c for c in info["triggerCalls"]
                               if c["function_id"] == heal["id"])
            info = session.trigger_action({
                "action": "remove", "trigger": trigger_id, "kind": "Action",
                "call": action_call["id"]})
            condition_call = next(c for c in info["triggerCalls"]
                                  if c["function_id"] == ready["id"])
            info = session.trigger_action({
                "action": "remove", "trigger": trigger_id, "kind": "Condition",
                "call": condition_call["id"]})
            info = session.trigger_action({
                "action": "remove_function", "function": heal["id"]})
            self.assertNotIn("AgentHeal", [f["name"] for f in info["triggerFunctions"]])
            info = session.trigger_action({
                "action": "remove_variable", "variable": counter["id"]})
            self.assertNotIn(counter["id"],
                             [v["id"] for v in info["triggerVariables"]])
            info = session.trigger_action({
                "action": "remove_trigger", "trigger": trigger_id})
            self.assertNotIn(trigger_id, [t["id"] for t in info["triggers"]])
            with AgentMapEditor(session.current) as editor:
                self.assertEqual("ok", editor.validate(session.current)["mapscript"])
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_trigger_action_rejects_unknown_variable_and_wrong_function_kind(self):
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            trigger_id = session.info()["triggers"][0]["id"]
            with self.assertRaisesRegex(visual_editor.VisualEditorError, "变量不存在"):
                session.trigger_action({
                    "action": "add", "trigger": trigger_id, "kind": "Action",
                    "function": "Wait", "parameters": ["", "1"],
                    "parameterExpressions": [{"kind": "variable", "id": "DEADBEEF"}, None]})
            session.trigger_action({
                "action": "add_function", "name": "AgentInt", "kind": "Function",
                "return_type": "int", "return_value": "1"})
            with self.assertRaisesRegex(visual_editor.VisualEditorError, "动作函数必须返回 void"):
                session.trigger_action({
                    "action": "add", "trigger": trigger_id, "kind": "Action",
                    "source": "custom", "function": "AgentInt", "parameters": []})
            with self.assertRaisesRegex(visual_editor.VisualEditorError, "触发器不存在"):
                session.trigger_action({
                    "action": "rename_trigger", "trigger": "DEADBEEF", "name": "X"})
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_trigger_custom_mapscript_modes_and_explicit_overwrite(self):
        import visual_editor
        with tempfile.TemporaryDirectory() as td:
            custom_map = Path(td) / "custom-script.SC2Map"
            custom_script = (b'include "TriggerLibs/NativeLib"\n\n'
                             b'// custom hand-written script\n'
                             b'void InitMap () {\n    MeleeInitOptions();\n}\n')
            with AgentMapEditor(SOURCE) as editor:
                editor.replace("MapScript.galaxy", custom_script, custom_map)
            session = visual_editor.VisualEditorSession(custom_map)
            try:
                info = session.info()
                self.assertTrue(info["mapScriptCustom"])
                trigger_id = info["triggers"][0]["id"]
                with self.assertRaisesRegex(visual_editor.VisualEditorError,
                                            "自定义脚本"):
                    session.trigger_action({
                        "action": "rename_trigger", "trigger": trigger_id,
                        "name": "Custom Renamed"})
                with AgentMapEditor(session.current) as editor:
                    self.assertEqual(custom_script, editor.read("MapScript.galaxy"))
                xml_only = session.trigger_action({
                    "action": "add_variable", "name": "CustomCounter", "type": "int",
                    "scope": "global", "initial": "0", "mapScriptMode": "xml-only"})
                self.assertIn("（仅触发器 XML）",
                              xml_only["history"]["entries"][-1]["label"])
                self.assertTrue(xml_only["mapScriptCustom"])
                self.assertTrue(any(v["name"] == "CustomCounter"
                                    for v in xml_only["triggerVariables"]))
                with AgentMapEditor(session.current) as editor:
                    self.assertEqual(custom_script, editor.read("MapScript.galaxy"))
                overwritten = session.trigger_action({
                    "action": "rename_trigger", "trigger": trigger_id,
                    "name": "Custom Regenerated", "mapScriptMode": "overwrite"})
                self.assertIn("（覆盖 MapScript）",
                              overwritten["history"]["entries"][-1]["label"])
                self.assertFalse(overwritten["mapScriptCustom"])
                with AgentMapEditor(session.current) as editor:
                    script = editor.read("MapScript.galaxy")
                    self.assertIn(b"Generated Map Script", script[:512])
                    self.assertEqual("ok", editor.validate(session.current)["mapscript"])
                with self.assertRaisesRegex(visual_editor.VisualEditorError,
                                            "mapScriptMode"):
                    session.trigger_action({
                        "action": "rename_trigger", "trigger": trigger_id,
                        "name": "Bad Mode", "mapScriptMode": "bogus"})
            finally:
                shutil.rmtree(session.workdir, ignore_errors=True)

    def test_data_panel_catalog_edit_fields_and_records(self):
        import data_editor
        import visual_editor
        button_member = r"Base.SC2Data\GameData\ButtonData.xml"
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            panel = session.data_info()
            self.assertIn("ButtonData.xml",
                          [item["filename"] for item in panel["catalogs"]])
            record = next(item for item in panel["records"]
                          if item["member"] == button_member
                          and item["tag"] == "CButton"
                          and item["id"] == "VoidImmortalShieldRestore")
            self.assertEqual("button", record["kind"])
            detail = session.data_record({
                "member": button_member, "tag": "CButton",
                "id": "VoidImmortalShieldRestore"})
            abil_cmd = next(field for field in detail["fields"]
                            if field["tag"] == "AbilCmd")
            self.assertEqual([0], abil_cmd["path"])
            self.assertEqual("RoboticsFacilityTrain,Train19", abil_cmd["value"])
            edited = session.data_edit({
                "action": "set_field", "member": button_member,
                "tag": "CButton", "id": "VoidImmortalShieldRestore",
                "path": abil_cmd["path"], "attr": "value",
                "value": "RoboticsFacilityTrain,Train18"})
            self.assertIn("修改字段 AbilCmd", edited["history"]["entries"][-1]["label"])
            detail = session.data_record({
                "member": button_member, "tag": "CButton",
                "id": "VoidImmortalShieldRestore"})
            self.assertEqual("RoboticsFacilityTrain,Train18",
                             next(field for field in detail["fields"]
                                  if field["tag"] == "AbilCmd")["value"])
            added = session.data_edit({
                "action": "add_field", "member": button_member,
                "tag": "CButton", "id": "VoidImmortalShieldRestore",
                "fieldTag": "Tooltip", "attr": "#text", "value": "文本初始"})
            self.assertIn("添加字段 Tooltip", added["history"]["entries"][-1]["label"])
            detail = session.data_record({
                "member": button_member, "tag": "CButton",
                "id": "VoidImmortalShieldRestore"})
            tooltip = next(field for field in detail["fields"]
                           if field["tag"] == "Tooltip")
            self.assertEqual("文本初始", tooltip["value"])
            self.assertEqual("#text", tooltip["valueAttr"])
            session.data_edit({
                "action": "set_field", "member": button_member,
                "tag": "CButton", "id": "VoidImmortalShieldRestore",
                "path": tooltip["path"], "attr": "#text", "value": "文本覆盖"})
            detail = session.data_record({
                "member": button_member, "tag": "CButton",
                "id": "VoidImmortalShieldRestore"})
            tooltip = next(field for field in detail["fields"]
                           if field["tag"] == "Tooltip")
            self.assertEqual("#text", tooltip["valueAttr"])
            self.assertEqual("文本覆盖", tooltip["value"])
            session.data_edit({
                "action": "remove_field", "member": button_member,
                "tag": "CButton", "id": "VoidImmortalShieldRestore",
                "path": tooltip["path"]})
            detail = session.data_record({
                "member": button_member, "tag": "CButton",
                "id": "VoidImmortalShieldRestore"})
            self.assertFalse(any(field["tag"] == "Tooltip"
                                 for field in detail["fields"]))
            session.data_edit({
                "action": "add_record", "member": button_member,
                "recordTag": "CButton", "id": "AgentButton",
                "parent": "VoidImmortalShieldRestore"})
            cloned = session.data_edit({
                "action": "clone_record", "member": button_member,
                "tag": "CButton", "id": "AgentButton", "new_id": "AgentButtonCopy"})
            self.assertIn("克隆记录 CButton:AgentButton -> AgentButtonCopy",
                          cloned["history"]["entries"][-1]["label"])
            panel = session.data_info()
            ids = [item["id"] for item in panel["records"]
                   if item["member"] == button_member]
            self.assertIn("AgentButton", ids)
            self.assertIn("AgentButtonCopy", ids)
            raw = session.data_raw({"member": button_member})
            self.assertIn("<Catalog", raw["text"])
            session.data_edit({
                "action": "remove_record", "member": button_member,
                "tag": "CButton", "id": "AgentButtonCopy"})
            session.data_edit({
                "action": "remove_record", "member": button_member,
                "tag": "CButton", "id": "AgentButton"})
            with self.assertRaises(data_editor.DataEditorError):
                session.data_edit({
                    "action": "clone_record", "member": button_member,
                    "tag": "CButton", "id": "VoidImmortalShieldRestore",
                    "new_id": "VoidImmortalShieldRestore"})
            with AgentMapEditor(session.current) as editor:
                self.assertEqual("ok", editor.validate(session.current)["catalog_data"]
                                 ["ButtonData.xml"])
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_assets_import_preview_refs_rename_delete(self):
        import base64
        import data_editor
        import visual_editor
        from io import BytesIO
        from PIL import Image
        buffer = BytesIO()
        Image.new("RGBA", (8, 8), (32, 160, 220, 255)).save(buffer, format="PNG")
        png_bytes = buffer.getvalue()
        button_member = r"Base.SC2Data\GameData\ButtonData.xml"
        icon_name = r"Assets\Textures\agent_icon.png"
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            self.assertEqual([], session.assets_info()["assets"])
            info = session.asset_action({
                "action": "import", "name": icon_name,
                "data_base64": base64.b64encode(png_bytes).decode("ascii")})
            self.assertIn("导入资产 " + icon_name,
                          info["history"]["entries"][-1]["label"])
            assets = session.assets_info()["assets"]
            icon = next(item for item in assets if item["name"] == icon_name)
            self.assertEqual("image", icon["kind"])
            self.assertEqual(len(png_bytes), icon["size"])
            self.assertEqual(0, icon["refCount"])
            self.assertEqual(b"\x89PNG", session.asset_preview(icon_name)[:4])
            session.data_edit({
                "action": "add_field", "member": button_member,
                "tag": "CButton", "id": "VoidImmortalShieldRestore",
                "fieldTag": "Icon", "value": icon_name})
            assets = session.assets_info()["assets"]
            icon = next(item for item in assets if item["name"] == icon_name)
            self.assertEqual(1, icon["refCount"])
            self.assertEqual("VoidImmortalShieldRestore", icon["refs"][0]["id"])
            with self.assertRaises(data_editor.DataEditorError):
                session.asset_action({
                    "action": "import", "name": icon_name,
                    "data_base64": base64.b64encode(png_bytes).decode("ascii")})
            session.asset_action({
                "action": "generate_wav",
                "name": r"Assets\Sounds\agent_beep.wav"})
            assets = session.assets_info()["assets"]
            wav = next(item for item in assets if item["name"] == r"Assets\Sounds\agent_beep.wav")
            self.assertEqual("audio", wav["kind"])
            _, wav_bytes = session.asset_raw(wav["name"])
            self.assertEqual(b"RIFF", wav_bytes[:4])
            renamed_name = r"Assets\Textures\agent_icon2.png"
            renamed = session.asset_action({
                "action": "rename", "name": icon_name, "newName": renamed_name})
            self.assertIn("同步引用 1 处",
                          renamed["history"]["entries"][-1]["label"])
            assets = session.assets_info()["assets"]
            names = [item["name"] for item in assets]
            self.assertNotIn(icon_name, names)
            self.assertIn(renamed_name, names)
            renamed_icon = next(item for item in assets if item["name"] == renamed_name)
            self.assertEqual(1, renamed_icon["refCount"])
            detail = session.data_record({
                "member": button_member, "tag": "CButton",
                "id": "VoidImmortalShieldRestore"})
            icon_field = next(field for field in detail["fields"]
                              if field["tag"] == "Icon")
            self.assertEqual(renamed_name, icon_field["value"])
            with self.assertRaisesRegex(data_editor.DataEditorError, "仍被 1 处引用"):
                session.asset_action({"action": "delete", "name": renamed_name})
            for bad_name in ("../evil.png", r"Assets\Textures\..\..\evil.png",
                             r"C:\evil.png", r"Assets\BadDir\evil.png"):
                with self.assertRaises(data_editor.DataEditorError):
                    session.asset_action({
                        "action": "import", "name": bad_name,
                        "data_base64": base64.b64encode(png_bytes).decode("ascii")})
            forced = session.asset_action({
                "action": "delete", "name": renamed_name, "force": True})
            self.assertIn("删除资产 " + renamed_name,
                          forced["history"]["entries"][-1]["label"])
            session.asset_action({
                "action": "delete", "name": r"Assets\Sounds\agent_beep.wav"})
            self.assertEqual([], session.assets_info()["assets"])
            with AgentMapEditor(session.current) as editor:
                self.assertEqual("ok", editor.validate(session.current)["catalog_data"]
                                 ["ButtonData.xml"])
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_add_catalog_preload_and_dds_m3_assets(self):
        import base64
        import struct
        import data_editor
        import visual_editor
        from io import BytesIO
        from PIL import Image

        def make_dds(width=4, height=4, color=(30, 120, 220, 255)):
            header = bytearray(b"DDS ")
            header += struct.pack("<I", 124)
            header += struct.pack("<I", 0x00081007)
            header += struct.pack("<II", height, width)
            header += struct.pack("<I", width * 4)
            header += struct.pack("<I", 0) + struct.pack("<I", 0)
            header += b"\x00" * 44
            header += struct.pack("<I", 32) + struct.pack("<I", 0x41)
            header += b"\x00" * 4 + struct.pack("<I", 32)
            header += struct.pack("<IIII", 0x00FF0000, 0x0000FF00,
                                  0x000000FF, 0xFF000000)
            header += struct.pack("<I", 0x1000) + b"\x00" * 16
            blue, green, red, alpha = color[2], color[1], color[0], color[3]
            pixels = bytes([blue, green, red, alpha]) * (width * height)
            return bytes(header) + pixels

        sound_member = r"Base.SC2Data\GameData\SoundData.xml"
        dds_name = r"Assets\Textures\agent_icon.dds"
        m3_name = r"Assets\Models\agent_model.m3"
        wav_name = r"Assets\Sounds\agent_tone.wav"
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            panel = session.data_info()
            self.assertIn("SoundData.xml", panel["availableCatalogs"])
            info = session.data_edit({
                "action": "add_catalog", "fileName": "SoundData.xml"})
            self.assertIn("新建 Catalog 文件 SoundData.xml",
                          info["history"]["entries"][-1]["label"])
            panel = session.data_info()
            self.assertIn("SoundData.xml", [item["filename"]
                                            for item in panel["catalogs"]])
            self.assertNotIn("SoundData.xml", panel["availableCatalogs"])
            with AgentMapEditor(session.current) as editor:
                includes = ET.fromstring(
                    editor.read(r"Base.SC2Data\GameData.xml"))
                paths = [item.get("path") for item in includes]
                self.assertIn("GameData/SoundData.xml", paths)
                self.assertIn("GameData/UnitData.xml", paths)
                self.assertIn(sound_member, editor.members)
            session.data_edit({
                "action": "add_record", "member": sound_member,
                "recordTag": "CSound", "id": "AgentTone"})
            dds_bytes = make_dds()
            info = session.asset_action({
                "action": "import", "name": dds_name,
                "data_base64": base64.b64encode(dds_bytes).decode("ascii"),
                "addPreload": True})
            self.assertIn("（加入 Preload）",
                          info["history"]["entries"][-1]["label"])
            icon = next(item for item in session.assets_info()["assets"]
                        if item["name"] == dds_name)
            self.assertEqual("image", icon["kind"])
            self.assertTrue(icon["preloaded"])
            self.assertIn("Preload.xml", [ref["member"] for ref in icon["refs"]])
            preview = session.asset_preview(dds_name)
            self.assertEqual(b"\x89PNG", preview[:4])
            self.assertEqual((4, 4), Image.open(BytesIO(preview)).size)
            m3_bytes = b"MD34" + b"\x00" * 64
            session.asset_action({
                "action": "import", "name": m3_name,
                "data_base64": base64.b64encode(m3_bytes).decode("ascii"),
                "addPreload": True})
            model = next(item for item in session.assets_info()["assets"]
                         if item["name"] == m3_name)
            self.assertEqual("model", model["kind"])
            self.assertTrue(model["preloaded"])
            self.assertEqual(m3_bytes, session.asset_raw(m3_name)[1])
            with self.assertRaisesRegex(data_editor.DataEditorError, "不是图片"):
                session.asset_preview(m3_name)
            info = session.asset_action({
                "action": "generate_wav", "name": wav_name,
                "addPreload": True})
            self.assertIn("（加入 Preload）",
                          info["history"]["entries"][-1]["label"])
            session.data_edit({
                "action": "add_field", "member": sound_member,
                "tag": "CSound", "id": "AgentTone",
                "fieldTag": "AssetArray", "attr": "File", "value": wav_name})
            wav = next(item for item in session.assets_info()["assets"]
                       if item["name"] == wav_name)
            self.assertEqual(2, wav["refCount"])
            self.assertTrue(wav["preloaded"])
            session.asset_action({"action": "preload_remove", "name": dds_name})
            icon = next(item for item in session.assets_info()["assets"]
                        if item["name"] == dds_name)
            self.assertFalse(icon["preloaded"])
            session.asset_action({"action": "preload_add", "name": dds_name})
            icon = next(item for item in session.assets_info()["assets"]
                        if item["name"] == dds_name)
            self.assertTrue(icon["preloaded"])
            new_wav = r"Assets\Sounds\agent_tone2.wav"
            renamed = session.asset_action({
                "action": "rename", "name": wav_name, "newName": new_wav})
            self.assertIn("同步引用 2 处",
                          renamed["history"]["entries"][-1]["label"])
            detail = session.data_record({
                "member": sound_member, "tag": "CSound", "id": "AgentTone"})
            asset_array = next(field for field in detail["fields"]
                               if field["tag"] == "AssetArray")
            self.assertEqual(new_wav, asset_array["value"])
            moved = next(item for item in session.assets_info()["assets"]
                         if item["name"] == new_wav)
            self.assertTrue(moved["preloaded"])
            self.assertEqual(2, moved["refCount"])
            with AgentMapEditor(session.current) as editor:
                self.assertEqual("ok", editor.validate(session.current)["preload"])
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_custom_unit_deep_stats_and_model_import(self):
        import base64
        import struct
        import custom_unit_editor
        import visual_editor

        def make_dds(width=4, height=4):
            header = bytearray(b"DDS ")
            header += struct.pack("<I", 124)
            header += struct.pack("<I", 0x00081007)
            header += struct.pack("<II", height, width)
            header += struct.pack("<I", width * 4)
            header += struct.pack("<I", 0) + struct.pack("<I", 0)
            header += b"\x00" * 44
            header += struct.pack("<I", 32) + struct.pack("<I", 0x41)
            header += b"\x00" * 4 + struct.pack("<I", 32)
            header += struct.pack("<IIII", 0x00FF0000, 0x0000FF00,
                                  0x000000FF, 0xFF000000)
            header += struct.pack("<I", 0x1000) + b"\x00" * 16
            return bytes(header) + bytes([30, 120, 220, 255]) * (width * height)

        model_bytes = b"MD34" + b"\x00" * 32
        portrait_bytes = b"MD34" + b"\x01" * 32
        dds_bytes = make_dds()
        assets = [
            {"member": r"Assets\Models\DeepBeast.m3",
             "data_base64": base64.b64encode(model_bytes).decode("ascii")},
            {"member": r"Assets\Portraits\DeepBeastPortrait.m3",
             "data_base64": base64.b64encode(portrait_bytes).decode("ascii")},
            {"member": r"Assets\Textures\deep_icon.dds",
             "data_base64": base64.b64encode(dds_bytes).decode("ascii")},
        ]
        raw_spec = {
            "id": "AgentDeepBeast", "parent": "Ultralisk",
            "model_path": r"Assets\Models\DeepBeast.m3",
            "portrait": r"Assets\Portraits\DeepBeastPortrait.m3",
            "icon": r"Assets\Textures\deep_icon.dds",
            "scale": 1.5, "scale_x": 1.5, "scale_y": 2.0, "scale_z": 1.2,
            "life": 2222, "speed": 3.4, "armor": 7, "shields": 450,
            "shield_regen": 3.5, "shield_regen_delay": 1.5,
            "life_regen": 2.5, "energy": 120, "energy_regen": 4,
            "radius": 1.25, "sight": 12, "food": 5,
            "cost_minerals": 250, "cost_vespene": 125,
            "skills": [{"type": "damage", "damage": 90}, {"type": "slow"}],
            "assets": assets,
        }
        normalized = custom_unit_editor.normalize_spec(raw_spec)
        self.assertEqual(7, normalized["armor"])
        self.assertEqual(450, normalized["shields"])
        self.assertEqual(3.5, normalized["shield_regen"])
        self.assertEqual(1.5, normalized["shield_regen_delay"])
        self.assertEqual(2.5, normalized["life_regen"])
        self.assertEqual(120, normalized["energy"])
        self.assertEqual(4, normalized["energy_regen"])
        self.assertEqual(1.25, normalized["radius"])
        self.assertEqual(12, normalized["sight"])
        self.assertEqual(5, normalized["food"])
        self.assertEqual(250, normalized["cost_minerals"])
        self.assertEqual(125, normalized["cost_vespene"])
        self.assertEqual((1.5, 2.0, 1.2),
                         (normalized["scale_x"], normalized["scale_y"],
                          normalized["scale_z"]))
        self.assertEqual(3, len(normalized["assets"]))
        ops = custom_unit_editor.gamedata_operations(normalized)["operations"]
        unit_xml = next(op["text"] for op in ops
                        if op["member"].endswith("UnitData.xml"))
        for tag, value in (("LifeArmor", "7"), ("LifeArmorLevel", "7"),
                           ("ShieldsStart", "450"), ("ShieldsMax", "450"),
                           ("ShieldRegenDelay", "1.500"),
                           ("ShieldRegenRate", "3.500"),
                           ("LifeRegenRate", "2.5000"),
                           ("EnergyStart", "120"), ("EnergyMax", "120"),
                           ("EnergyRegenRate", "4.0000"),
                           ("Radius", "1.2500"), ("Sight", "12"),
                           ("Food", "5")):
            self.assertIn(f'<{tag} value="{value}"/>', unit_xml)
        self.assertIn('<CostResource index="Minerals" value="250"/>', unit_xml)
        self.assertIn('<CostResource index="Vespene" value="125"/>', unit_xml)
        model_xml = next(op["text"] for op in ops
                         if op["member"].endswith("ModelData.xml"))
        self.assertIn('value="1.500000,2.000000,1.200000"', model_xml)
        embedded = {op["member"]: op.get("data_base64") for op in ops
                    if op["member"].startswith("Assets\\")}
        self.assertEqual(base64.b64encode(model_bytes).decode("ascii"),
                         embedded[r"Assets\Models\DeepBeast.m3"])
        self.assertEqual(base64.b64encode(portrait_bytes).decode("ascii"),
                         embedded[r"Assets\Portraits\DeepBeastPortrait.m3"])
        self.assertEqual(base64.b64encode(dds_bytes).decode("ascii"),
                         embedded[r"Assets\Textures\deep_icon.dds"])
        parsed = custom_unit_editor.spec_from_brief(
            "设计一个自定义单位：雷兽，护甲 5，护盾值 300，能量 100，"
            "视野 12，人口 4，晶体矿 150，速度 3")
        self.assertEqual(5, parsed["armor"])
        self.assertEqual(300, parsed["shields"])
        self.assertEqual(100, parsed["energy"])
        self.assertEqual(12, parsed["sight"])
        self.assertEqual(4, parsed["food"])
        self.assertEqual(150, parsed["cost_minerals"])
        with tempfile.TemporaryDirectory() as td:
            session = visual_editor.VisualEditorSession(SOURCE)
            built = None
            try:
                payload = {
                    "customUnit": {key: value for key, value in raw_spec.items()
                                   if key != "assets"},
                    "assets": assets,
                    "name": "Deep Unit Test",
                    "out": str(Path(td) / "deep_unit.SC2Map"),
                }
                preview = session.preview_custom_unit(payload)
                self.assertEqual("AgentDeepBeast", preview["spec"]["id"])
                self.assertEqual(3, preview["counts"]["assets"])
                self.assertEqual(3, len(preview["assetMembers"]))
                self.assertNotIn("data_base64", preview["spec"]["assets"][0])
                self.assertIn("LifeArmor", preview["unitXml"])
                self.assertIn("ShieldsMax", preview["unitXml"])
                built = session.build_custom_unit(payload)
                info = built.info()
                self.assertEqual("custom_unit", info["generatedPlan"]["mode"])
                self.assertEqual("AgentDeepBeast",
                                 info["generatedPlan"]["unit"]["id"])
                for asset in assets:
                    self.assertIn(asset["member"], info["members"])
                with AgentMapEditor(built.current) as editor:
                    unit_data = editor.read(
                        r"Base.SC2Data\GameData\UnitData.xml").decode("utf-8")
                    self.assertIn('<LifeArmor value="7"/>', unit_data)
                    self.assertIn('<ShieldsMax value="450"/>', unit_data)
                    self.assertIn('Assets\\Textures\\deep_icon.dds',
                                  editor.read(
                                      r"Base.SC2Data\GameData\ActorData.xml"
                                  ).decode("utf-8"))
                    self.assertEqual(model_bytes,
                                     editor.read(r"Assets\Models\DeepBeast.m3"))
                    self.assertEqual(dds_bytes,
                                     editor.read(r"Assets\Textures\deep_icon.dds"))
            finally:
                if built is not None:
                    shutil.rmtree(built.workdir, ignore_errors=True)
                shutil.rmtree(session.workdir, ignore_errors=True)

    def test_custom_unit_brief_parse_endpoint(self):
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            data = session.parse_custom_unit_brief(
                "设计一个雷兽，护甲 5，护盾值 300，能量 100，视野 12，"
                "人口 4，晶体矿 150，速度 3")
            spec = data["spec"]
            self.assertEqual("Ultralisk", spec["parent"])
            self.assertEqual(5, spec["armor"])
            self.assertEqual(300, spec["shields"])
            self.assertEqual(100, spec["energy"])
            self.assertEqual(12, spec["sight"])
            self.assertEqual(4, spec["food"])
            self.assertEqual(150, spec["cost_minerals"])
            self.assertEqual(3.0, spec["speed"])
            with self.assertRaisesRegex(visual_editor.VisualEditorError, "未识别"):
                session.parse_custom_unit_brief("今天天气不错")
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_trigger_nested_expression_gui_payload(self):
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            trigger_id = session.info()["triggers"][0]["id"]
            info = session.trigger_action({
                "action": "add_variable", "name": "Counter", "type": "int",
                "scope": "global", "initial": "0"})
            counter = next(v for v in info["triggerVariables"]
                           if v["name"] == "Counter")
            info = session.trigger_action({
                "action": "add_function", "name": "AgentLog", "kind": "Action",
                "parameters": [{"name": "message", "type": "string"}]})
            fn = next(f for f in info["triggerFunctions"]
                      if f["name"] == "AgentLog")
            info = session.trigger_action({
                "action": "add", "trigger": trigger_id, "kind": "Action",
                "source": "custom", "function": fn["id"], "parameters": [""],
                "parameterExpressions": [{
                    "kind": "call_expression", "source": "native",
                    "function": "IntToString", "parameters": [""],
                    "parameterExpressions": [
                        {"kind": "variable", "id": counter["id"]}],
                }],
            })
            with AgentMapEditor(session.current) as editor:
                self.assertEqual("ok", editor.validate(session.current)["mapscript"])
                script = editor.read("MapScript.galaxy")
                self.assertIn(b"AgentLog(IntToString(gv_Counter));", script)
            call = next(c for c in info["triggerCalls"]
                        if c.get("function_id") == fn["id"])
            self.assertEqual("function_call",
                             call["parameters"][0]["expression"]["kind"])
            nested_id = call["parameters"][0]["expression"]["id"]
            nested = next(c for c in info["triggerCalls"]
                          if c["id"] == nested_id)
            self.assertEqual("IntToString", nested["name"])
            self.assertEqual({"kind": "variable", "id": counter["id"]},
                             nested["parameters"][0]["expression"])
            with self.assertRaisesRegex(visual_editor.VisualEditorError,
                                        "必须有返回值"):
                session.trigger_action({
                    "action": "add", "trigger": trigger_id, "kind": "Action",
                    "source": "custom", "function": fn["id"],
                    "parameters": [""],
                    "parameterExpressions": [{
                        "kind": "call_expression", "source": "native",
                        "function": "UnitClearSelection", "parameters": ["1"],
                    }],
                })
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_native_writeback_merge_and_auto_sync(self):
        import hashlib
        import native_editor
        import visual_editor
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            source_copy = Path(td) / "src.SC2Map"
            shutil.copyfile(SOURCE, source_copy)
            session = visual_editor.VisualEditorSession(source_copy)
            native = native_editor.NativeEditorSession(Path(td) / "build")
            base = Path(td) / "base.SC2Map"
            native_copy = Path(td) / "native.SC2Map"
            shutil.copyfile(source_copy, base)
            shutil.copyfile(source_copy, native_copy)
            native.base_path = base
            native.copy_path = native_copy
            native.copy_sha = hashlib.sha256(native_copy.read_bytes()).hexdigest()
            native.session_id = session.id
            native.session_revision = session.revision
            stage = Path(td) / "stage.SC2Map"
            try:
                session.data_edit({
                    "action": "add_field",
                    "member": r"Base.SC2Data\GameData\ButtonData.xml",
                    "tag": "CButton", "id": "VoidImmortalShieldRestore",
                    "fieldTag": "Tooltip", "value": "Web side"})
                with AgentMapEditor(native_copy) as editor:
                    editor.set_metadata(stage, name="Native Saved",
                                        author="Native", description="")
                os.replace(stage, native_copy)
                merged = session.apply_native_writeback(native, strategy="auto")
                self.assertEqual("Native Saved", merged["info"]["metadata"]["name"])
                detail = session.data_record({
                    "member": r"Base.SC2Data\GameData\ButtonData.xml",
                    "tag": "CButton", "id": "VoidImmortalShieldRestore"})
                self.assertTrue(any(field["tag"] == "Tooltip"
                                    and field["value"] == "Web side"
                                    for field in detail["fields"]))
                self.assertIn("原生编辑器回写",
                              merged["info"]["history"]["entries"][-1]["label"])
                self.assertFalse(native._copy_changed_locked())
                session.update_metadata({"name": "Web Name"})
                with AgentMapEditor(native_copy) as editor:
                    editor.set_metadata(stage, name="Native Name",
                                        author="Native", description="")
                os.replace(stage, native_copy)
                with self.assertRaisesRegex(native_editor.NativeEditorError,
                                            "合并冲突"):
                    session.apply_native_writeback(native, strategy="auto")
                forced = session.apply_native_writeback(native, strategy="prefer_native")
                self.assertEqual("Native Name", forced["info"]["metadata"]["name"])
                self.assertIn("prefer_native",
                              forced["info"]["history"]["entries"][-1]["label"])
                visual_editor.STORE.session = session
                visual_editor.STORE.events = []
                status = {
                    "running": True, "loaded": True, "copyChanged": False,
                    "sessionId": session.id,
                    "sessionRevision": session.revision - 1, "copySha": "abc",
                }
                with patch.object(visual_editor.NATIVE, "status",
                                  return_value=status), \
                        patch.object(visual_editor.NATIVE, "reopen_current") as reopen:
                    visual_editor.STORE.sync_native()
                reopen.assert_called_once()
                args, kwargs = reopen.call_args
                self.assertEqual(session.current, args[0])
                self.assertEqual(session.id, kwargs.get("session_id"))
                self.assertEqual(session.revision, kwargs.get("session_revision"))
                self.assertTrue(any(
                    event["tool"] == "native-editor" and "自动重载" in event["message"]
                    for event in visual_editor.STORE.events))
            finally:
                visual_editor.STORE.session = None
                visual_editor.STORE.events = []
                shutil.rmtree(session.workdir, ignore_errors=True)

    def test_ui_designer_spec_preview_and_build(self):
        import ui_designer
        import visual_editor
        spec = ui_designer.default_spec()
        svg = ui_designer.render_svg(spec)
        self.assertIn("<svg", svg)
        self.assertIn("确认部署", svg)
        galaxy = ui_designer.generate_galaxy(spec)
        for needle in ("DialogCreate", "CreateDialogItemButton", "BoardCreate",
                       "TextTagCreate", "BankValueSetFromInt"):
            self.assertIn(needle, galaxy["galaxy"])
        self.assertEqual(5, galaxy["counts"]["controls"])
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            out = session.workdir / "ui-probe.SC2Map"
            built = session.ui_build({"out": str(out)})
            try:
                self.assertEqual("ui", built.generated_acceptance["mode"])
                self.assertIn("UIDesignLib.galaxy", built.info()["members"])
            finally:
                shutil.rmtree(built.workdir, ignore_errors=True)
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_metadata_cliff_and_trigger_names(self):
        import visual_editor
        session = visual_editor.VisualEditorSession(SOURCE)
        try:
            info = session.info()
            self.assertIn("name", info["metadata"])
            trigger = info["triggers"][0]
            self.assertIn("TriggerAddEventMapInit", trigger["eventNames"])
            self.assertIn("MeleeInitResources", trigger["actionNames"])
            self.assertEqual(4, info["grid"]["cliffLevels"][0])
            edited = session.edit_terrain({
                "op": "cliff", "x": 20, "y": 20, "radius": 2, "level": 6})
            self.assertIn("悬崖", edited["history"]["entries"][-1]["label"])
            self.assertEqual(6, edited["grid"]["cliffLevels"][20 * 128 + 20])
            updated = session.update_metadata({
                "name": "中文测试地图", "author": "测试作者", "description": "描述"})
            self.assertEqual("中文测试地图", updated["metadata"]["name"])
            self.assertEqual("测试作者", updated["metadata"]["author"])
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)

    def test_logic_graph_extracts_catalog_nodes_and_edges(self):
        import urllib.request
        import logic_graph
        import visual_editor
        with AgentMapEditor(SOURCE) as editor:
            graph = logic_graph.build_logic_graph(editor)
        self.assertGreaterEqual(graph["stats"]["nodes"], 3)
        self.assertGreaterEqual(graph["stats"]["edges"], 1)
        kinds = graph["stats"]["kinds"]
        self.assertIn("unit", kinds)
        self.assertIn("ability", kinds)
        session = visual_editor.VisualEditorSession(SOURCE)
        visual_editor.STORE.session = session
        server = visual_editor.ThreadingHTTPServer(("127.0.0.1", 0), visual_editor.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with urllib.request.urlopen(base + "/api/logic") as response:
                payload = json.loads(response.read().decode("utf-8"))
            self.assertEqual(graph["stats"]["nodes"], payload["stats"]["nodes"])
            self.assertTrue(all(node["id"].startswith(node["tag"] + ":")
                                for node in payload["nodes"]))
        finally:
            server.shutdown()
            server.server_close()
            shutil.rmtree(session.workdir, ignore_errors=True)
            visual_editor.STORE.session = None

    def test_native_editor_session_idle_and_safe_close(self):
        import native_editor
        session = native_editor.NativeEditorSession(Path(tempfile.gettempdir()))
        status = session.status()
        self.assertEqual("idle", status["stage"])
        self.assertFalse(status["running"])
        closed = session.close()
        self.assertEqual("closed", closed["stage"])
        self.assertIsNone(closed["pid"])

    @staticmethod
    def _overwrite_metadata(target: Path, name: str) -> None:
        stage = target.with_name(target.name + ".stage.SC2Map")
        with AgentMapEditor(target) as editor:
            editor.set_metadata(stage, name=name, author="MCP", description="external")
        os.replace(stage, target)

    def test_external_sync_reload_clean_and_dirty(self):
        import visual_editor
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "sync_src.SC2Map"
            shutil.copyfile(SOURCE, src)
            session = visual_editor.VisualEditorSession(src)
            try:
                state = session.sync_state()
                self.assertFalse(state["dirty"])
                self.assertFalse(state["externalChanged"])
                self.assertIsNone(session.external_sha())
                self._overwrite_metadata(src, "外部版本A")
                self.assertIsNotNone(session.external_sha())
                self.assertFalse(session.is_dirty())
                reloaded = session.reload_from_source()
                self.assertEqual("外部版本A", reloaded["metadata"]["name"])
                self.assertFalse(reloaded["sync"]["dirty"])
                self.assertFalse(reloaded["sync"]["externalChanged"])
                self.assertIsNone(session.external_sha())
                session.update_metadata({"name": "本地编辑"})
                self.assertTrue(session.is_dirty())
                self._overwrite_metadata(src, "外部版本B")
                with self.assertRaises(visual_editor.VisualEditorError):
                    session.reload_from_source()
                forced = session.reload_from_source("重载外部版本", force=True)
                self.assertEqual("外部版本B", forced["metadata"]["name"])
                self.assertFalse(forced["sync"]["dirty"])
                self.assertIsNone(session.external_sha())
                self.assertEqual("重载外部版本", forced["history"]["entries"][-1]["label"])
            finally:
                shutil.rmtree(session.workdir, ignore_errors=True)

    def test_http_sync_mcp_notify_pending_and_force_reload(self):
        import urllib.error
        import urllib.request
        import visual_editor
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "http_sync.SC2Map"
            other = Path(td) / "other_map.SC2Map"
            shutil.copyfile(SOURCE, src)
            shutil.copyfile(SOURCE, other)
            session = visual_editor.VisualEditorSession(src)
            visual_editor.STORE.session = session
            visual_editor.STORE.events = []
            server = visual_editor.ThreadingHTTPServer(("127.0.0.1", 0), visual_editor.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_address[1]}"

            def get(path):
                with urllib.request.urlopen(base + path) as response:
                    return json.loads(response.read().decode("utf-8"))

            def post(path, payload):
                data = json.dumps(payload).encode("utf-8")
                request = urllib.request.Request(
                    base + path, data=data, method="POST",
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(request) as response:
                    return json.loads(response.read().decode("utf-8"))

            try:
                state = get("/api/sync")
                self.assertEqual(session.id, state["session"])
                self.assertFalse(state["dirty"])
                self.assertEqual([], state["events"])
                self._overwrite_metadata(src, "MCP版本1")
                notified = post("/api/mcp/notify", {
                    "path": str(src), "tool": "sc2_vibe_apply",
                    "summary": "tower_defense"})
                self.assertTrue(notified["ok"])
                self.assertEqual("applied", notified["event"]["status"])
                self.assertIsNone(notified["info"])
                self.assertEqual("MCP版本1", get("/api/info")["metadata"]["name"])
                state = get("/api/sync")
                self.assertEqual("applied", state["events"][-1]["status"])
                self.assertEqual("sc2_vibe_apply", state["events"][-1]["tool"])
                self.assertFalse(state["externalChanged"])
                session.update_metadata({"name": "网页本地编辑"})
                self._overwrite_metadata(src, "MCP版本2")
                pending = post("/api/mcp/notify", {
                    "path": str(src), "tool": "sc2_vibe_apply"})
                self.assertEqual("pending", pending["event"]["status"])
                self.assertIsNone(pending["info"])
                state = get("/api/sync")
                self.assertTrue(state["dirty"])
                self.assertTrue(state["externalChanged"])
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    post("/api/reload", {})
                self.assertEqual(400, ctx.exception.code)
                reloaded = post("/api/reload", {"force": True})
                self.assertEqual("MCP版本2", reloaded["metadata"]["name"])
                self.assertFalse(reloaded["sync"]["dirty"])
                self.assertFalse(reloaded["sync"]["externalChanged"])
                other_event = post("/api/mcp/notify", {
                    "path": str(other), "tool": "sc2_vibe_run",
                    "summary": "tavern"})
                self.assertEqual("available", other_event["event"]["status"])
                self.assertEqual(str(other), other_event["event"]["path"])
                self.assertIsNone(other_event["info"])
            finally:
                server.shutdown()
                server.server_close()
                shutil.rmtree(session.workdir, ignore_errors=True)
                visual_editor.STORE.session = None
                visual_editor.STORE.events = []

    def test_file_watch_sync_auto_reloads_clean_and_flags_dirty(self):
        import urllib.request
        import visual_editor
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "watch_src.SC2Map"
            shutil.copyfile(SOURCE, src)
            session = visual_editor.VisualEditorSession(src)
            visual_editor.STORE.session = session
            visual_editor.STORE.events = []
            server = visual_editor.ThreadingHTTPServer(("127.0.0.1", 0), visual_editor.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"http://127.0.0.1:{server.server_address[1]}"

            def get_sync():
                with urllib.request.urlopen(base + "/api/sync") as response:
                    return json.loads(response.read().decode("utf-8"))

            try:
                before = get_sync()
                self.assertFalse(before["reloaded"])
                self._overwrite_metadata(src, "文件监听版本1")
                after = get_sync()
                self.assertTrue(after["reloaded"])
                self.assertGreater(after["revision"], before["revision"])
                self.assertEqual("file-watch", after["events"][-1]["tool"])
                self.assertEqual("applied", after["events"][-1]["status"])
                self.assertFalse(after["externalChanged"])
                self.assertEqual("文件监听版本1", session.info()["metadata"]["name"])
                session.update_metadata({"name": "本地编辑"})
                self._overwrite_metadata(src, "文件监听版本2")
                first = get_sync()
                second = get_sync()
                self.assertTrue(first["dirty"])
                self.assertTrue(first["externalChanged"])
                self.assertTrue(second["externalChanged"])
                self.assertEqual(len(first["events"]), len(second["events"]))
                self.assertEqual("pending", second["events"][-1]["status"])
                self.assertEqual("file-watch", second["events"][-1]["tool"])
                reloaded = visual_editor.STORE.reload(force=True)
                self.assertEqual("文件监听版本2", reloaded["metadata"]["name"])
                self.assertFalse(reloaded["sync"]["dirty"])
            finally:
                server.shutdown()
                server.server_close()
                shutil.rmtree(session.workdir, ignore_errors=True)
                visual_editor.STORE.session = None
                visual_editor.STORE.events = []

    def test_mcp_server_pushes_editor_notification(self):
        import importlib.util
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        captured = []

        class CaptureHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                captured.append({"path": self.path, "body": body})
                data = json.dumps({"ok": True, "event": {
                    "status": "applied", "message": "已自动重载"}}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, fmt, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), CaptureHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        spec = importlib.util.spec_from_file_location(
            "sc2_vibe_server_under_test",
            HERE.parent / "plugins" / "sc2-vibe" / "server.py")
        module = importlib.util.module_from_spec(spec)
        old_url = os.environ.get("SC2_VIBE_EDITOR_URL")
        spec.loader.exec_module(module)
        original_url = module.EDITOR_URL
        module.EDITOR_URL = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            applied = module._attach_editor_sync(
                {"mode": "tower_defense"}, "build/visual_editor/push_demo.SC2Map",
                "sc2_vibe_apply", dry_run=False)
            self.assertTrue(applied["editorSync"]["notified"])
            self.assertEqual("applied", applied["editorSync"]["status"])
            self.assertEqual(1, len(captured))
            self.assertEqual("/api/mcp/notify", captured[0]["path"])
            self.assertTrue(captured[0]["body"]["path"].endswith("push_demo.SC2Map"))
            self.assertEqual("sc2_vibe_apply", captured[0]["body"]["tool"])
            self.assertEqual("tower_defense", captured[0]["body"]["summary"])
            dry = module._attach_editor_sync(
                {"mode": "tower_defense"}, "build/visual_editor/dry_demo.SC2Map",
                "sc2_vibe_apply", dry_run=True)
            self.assertFalse(dry["editorSync"]["notified"])
            self.assertEqual(1, len(captured))
            module.EDITOR_URL = "http://127.0.0.1:9"
            offline = module._attach_editor_sync(
                {"mode": "wave_defense"}, "build/visual_editor/offline.SC2Map",
                "sc2_vibe_run", dry_run=False)
            self.assertFalse(offline["editorSync"]["notified"])
        finally:
            module.EDITOR_URL = original_url
            if old_url is not None:
                os.environ["SC2_VIBE_EDITOR_URL"] = old_url
            server.shutdown()
            server.server_close()


class TerrainEditorTests(unittest.TestCase):
    """地形二进制：读取、四种原语写入、越界拒绝。"""

    def test_terrain_summary_and_readbacks(self):
        with AgentMapEditor(SOURCE) as editor:
            summary = terrain_editor.terrain_summary(editor)
            self.assertEqual((129, 129), (summary["width"], summary["height"]))
            self.assertEqual({2: 16384}, summary["flagHistogram"])
            self.assertEqual(0, summary["heightRaw"]["range"])
            vertex = terrain_editor.get_vertex(editor, 64, 64)
            self.assertAlmostEqual(8.0, vertex["worldHeight"], places=3)
            self.assertAlmostEqual(8.0, vertex["syncHeight"], places=3)
            cell = terrain_editor.get_cell(editor, 64, 64)
            self.assertEqual(2, cell["flags"])
            self.assertEqual(4, cell["cliffLevel"])
            self.assertEqual([15, 0, 0, 0, 0, 0, 0, 0], cell["textureWeights"])
            self.assertEqual(0, cell["textureIndex"])

    def test_terrain_plan_edits_all_binaries(self):
        plan = {"operations": [
            {"op": "raise-area", "x0": 60, "y0": 60, "x1": 68, "y1": 68,
             "height": 8.75},
            {"op": "set-flags", "x": 70, "y": 70, "flags": 0},
            {"op": "set-texture-name", "index": 1, "name": "CharDirt"},
            {"op": "set-texture", "x": 64, "y": 64,
             "weights": [0, 15, 0, 0, 0, 0, 0, 0], "texture": 1},
            {"op": "set-cliff", "x": 32, "y": 32, "flags": 1,
             "cliffId": 1, "variation": 0, "cliffLevel": 6},
            {"op": "patch-raw", "member": "t3VertCol", "offset": 32,
             "hex": "01020304"},
        ]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "terrain-plan.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                result = terrain_editor.apply_terrain_plan(editor, plan, out)
                self.assertEqual(
                    ["t3CellFlags", "t3HeightMap", "t3SyncCliffLevel",
                     "t3SyncHeightMap", "t3SyncTextureInfo", "t3Terrain.xml",
                     "t3TextureMasks", "t3VertCol"], result["terrain_members"])
                self.assertEqual("ok", editor.validate(out)["header_md5"])
            with AgentMapEditor(out) as editor:
                vertex = terrain_editor.get_vertex(editor, 64, 64)
                self.assertAlmostEqual(8.75, vertex["worldHeight"], places=3)
                self.assertAlmostEqual(8.75, vertex["syncHeight"], places=3)
                blocked = terrain_editor.get_cell(editor, 70, 70)
                self.assertEqual(0, blocked["flags"])
                textured = terrain_editor.get_cell(editor, 64, 64)
                self.assertEqual([0, 15, 0, 0, 0, 0, 0, 0],
                                 textured["textureWeights"])
                self.assertEqual(1, textured["textureIndex"])
                self.assertEqual(6, textured["cliffLevel"])
                self.assertEqual(1, textured["cliff"]["cliffId"])
                self.assertEqual(b"\x01\x02\x03\x04",
                                 editor.read("t3VertCol")[32:36])
                root = ET.fromstring(editor.read("t3Terrain.xml"))
                names = {item.get("name") for item in
                         root.findall("heightMap/textureList/texture")}
                self.assertIn("CharDirt", names)
                summary = terrain_editor.terrain_summary(editor)
                self.assertEqual({0: 1, 2: 16383}, summary["flagHistogram"])

    def test_terrain_plan_after_add_file_preserves_all_members(self):
        # 回归：BET 加宽时不能覆盖其后的经典哈希表，否则 HET 能查到但
        # _find_named_block 会漏掉某个成员（曾漏 AbilData）。
        plan = {"operations": [
            {"op": "raise-area", "x0": 36, "y0": 36, "x1": 44, "y1": 44,
             "height": 8.75},
            {"op": "set-texture-name", "index": 1, "name": "CharDirt"},
            {"op": "set-cliff", "x": 32, "y": 32, "flags": 1, "cliffId": 1,
             "cliffLevel": 6},
        ]}
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "terrain-added.SC2Map"
            out = Path(td) / "terrain-added-edit.SC2Map"
            with AgentMapEditor(SOURCE) as editor:
                editor.add_file("AgentTest/terrain_probe.txt", b"probe\n", base)
            with AgentMapEditor(base) as source:
                expected = list(source.members)
                terrain_editor.apply_terrain_plan(source, plan, out)
            with AgentMapEditor(out) as editor:
                for member in expected:
                    self.assertIsNotNone(
                        editor.map._find_named_block(member), member)
                self.assertIn("AgentTest\\terrain_probe.txt",
                              editor.members)
                self.assertEqual("ok", editor.validate(out)["bet"])

    def test_terrain_plan_rejects_out_of_range(self):
        bad_plans = [
            {"operations": [{"op": "set-height", "x": 999, "y": 0,
                             "height": 8.0}]},
            {"operations": [{"op": "set-height", "x": 1, "y": 1,
                             "height": 12.0}]},
            {"operations": [{"op": "set-flags", "x": 1, "y": 1,
                             "flags": 256}]},
            {"operations": [{"op": "set-texture", "x": 1, "y": 1,
                             "weights": [16, 0, 0, 0, 0, 0, 0, 0]}]},
            {"operations": [{"op": "set-cliff", "x": 999, "y": 0,
                             "flags": 1, "cliffId": 1, "cliffLevel": 1}]},
            {"operations": [{"op": "patch-raw", "member": "t3VertCol",
                             "offset": 0, "hex": "00"}]},
            {"operations": [{"op": "patch-raw", "member": "t3VertCol",
                             "offset": 999999, "hex": "00"}]},
        ]
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bad-terrain.SC2Map"
            for plan in bad_plans:
                with AgentMapEditor(SOURCE) as editor:
                    with self.assertRaises(terrain_editor.TerrainError):
                        terrain_editor.apply_terrain_plan(editor, plan, out)
                    self.assertFalse(out.exists())

    def test_terrain_cli_readback(self):
        proc = subprocess.run(
            [sys.executable, str(HERE / "editor_agent.py"), "terrain-vertex",
             str(SOURCE), "64", "64"],
            check=True, capture_output=True, text=True, encoding="utf-8",
            env=_python_env())
        payload = json.loads(proc.stdout)
        self.assertEqual(64, payload["x"])
        self.assertAlmostEqual(8.0, payload["syncHeight"], places=3)


class AtmosphereTests(unittest.TestCase):
    """氛围插件核心：只碰 t3Terrain.xml 文本 + Minimap.tga + 元数据。"""

    def test_info_reads_tileset_textures_and_minimap(self):
        import atmosphere
        info = atmosphere.atmosphere_info(SOURCE)
        self.assertEqual("Char", info["tileset"])
        self.assertEqual([{"index": 0, "name": "CharDirtLight"}], info["textures"])
        self.assertEqual(128, info["minimap"]["width"])
        self.assertEqual(24, info["minimap"]["bpp"])
        self.assertIn("char-detail", info["presets"])

    def test_apply_preset_metadata_and_minimap(self):
        import atmosphere
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "atmo.SC2Map"
            result = atmosphere.apply_atmosphere(
                SOURCE, out, preset="char-detail", name="Atmo Test",
                author="Agent", description="atmosphere", minimap="heightmap")
            self.assertEqual(["terrain-set", "metadata", "minimap:char"],
                             result["operations"])
            self.assertEqual("24 24 0 0", result["uv_tiling"])
            self.assertEqual("ok", result["validation"]["attributes"])
            self.assertEqual("ok", result["validation"]["het"])
            self.assertEqual(49196, result["minimap"]["size"])
            with AgentMapEditor(out) as editor:
                root = ET.fromstring(editor.read("t3Terrain.xml"))
                self.assertEqual("24.000000 24.000000 0.000000 0.000000 ",
                                 root.find("heightMap").get("uvtiling"))
            info = atmosphere.atmosphere_info(out)
            self.assertEqual("Atmo Test", info["metadata"]["name"])
            self.assertEqual("atmosphere", info["metadata"]["description"])

    def test_invalid_texture_error_leaves_no_temp(self):
        import atmosphere
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "bad.SC2Map"
            with self.assertRaisesRegex(RuntimeError, "名字非法"):
                atmosphere.apply_atmosphere(SOURCE, out, textures={0: "../evil"})
            self.assertFalse(out.exists())
            self.assertEqual([], list(Path(td).glob("*.SC2Map")))

    def test_mcp_server_survives_tool_error(self):
        server = HERE.parent / "plugins" / "sc2-atmosphere" / "server.py"
        with tempfile.TemporaryDirectory() as td:
            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "sc2_atmosphere_apply",
                    "arguments": {"map": str(SOURCE), "out": str(Path(td) / "bad.SC2Map"),
                                  "textures": {"0": "../evil"}}}},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            ]
            proc = subprocess.run([sys.executable, str(server)],
                                  input="\n".join(json.dumps(item) for item in requests) + "\n",
                                  capture_output=True, text=True, encoding="utf-8", env=_python_env(), timeout=60)
        self.assertEqual(0, proc.returncode)
        responses = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        by_id = {item["id"]: item for item in responses}
        self.assertTrue(by_id[2]["result"]["isError"])
        self.assertIn("名字非法", by_id[2]["result"]["content"][0]["text"])
        self.assertEqual(6, len(by_id[3]["result"]["tools"]))

    def test_dry_run_does_not_write(self):
        import atmosphere
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "dry.SC2Map"
            result = atmosphere.apply_atmosphere(SOURCE, out, preset="char-detail",
                                                 name="Dry", minimap="heightmap",
                                                 dry_run=True)
            self.assertTrue(result["dry_run"])
            self.assertEqual(["terrain-set", "metadata", "minimap:char"],
                             result["operations"])
            self.assertFalse(out.exists())
            self.assertEqual([], list(Path(td).glob("*.SC2Map")))

    def test_preset_tileset_mismatch_is_rejected(self):
        import atmosphere
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "mismatch.SC2Map"
            with self.assertRaisesRegex(ValueError, "只适用于 BraxisAlpha"):
                atmosphere.apply_atmosphere(SOURCE, out, preset="rust")
            self.assertFalse(out.exists())

    def test_map_preview_png_overlays_objects(self):
        import atmosphere
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "preview.png"
            result = atmosphere.render_map_png(SOURCE, out, size=128)
            self.assertTrue(out.is_file())
            self.assertEqual((128, 128), (result["width"], result["height"]))
            self.assertGreater(result["units"], 0)
            self.assertTrue(out.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_minimap_tga_is_standard_24bit(self):
        import atmosphere
        tga = atmosphere.render_minimap_tga(SOURCE, palette="mono")
        self.assertEqual(49196, len(tga))
        self.assertEqual(2, tga[2])
        self.assertEqual((128, 128), struct.unpack_from("<HH", tga, 12))
        self.assertEqual(24, tga[16])
        self.assertEqual(0x20, tga[17])
        self.assertTrue(tga.endswith(b"TRUEVISION-XFILE.\x00"))

    def test_apply_without_any_change_is_rejected(self):
        import atmosphere
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(ValueError, "没有请求任何修改"):
                atmosphere.apply_atmosphere(SOURCE, Path(td) / "noop.SC2Map")


class VibeEditorTests(unittest.TestCase):
    """氛围编程：brief -> plan -> apply -> iterate（运行时验收不放进单测）。"""

    BRIEF = ("做一个 2 人合作防守，Char 地图，守住 8 波，每波给 120 矿，"
             "夜晚氛围，标题叫 Vibe Wave Defense")
    TD_BRIEF = ("做一个单人星际塔防，Char 地图，6 波，3 座防御塔，20 点生命，"
                "敌人是虫族小狗，标题叫「Char Tower Defense」")

    def test_custom_unit_plan_uses_runtime_template(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "设计一个雷兽，身上挂载虚空舰，技能是范围伤害")
        self.assertEqual("custom_unit", plan["mode"])
        self.assertEqual("runtime", plan["template"])
        self.assertEqual("AgentVoidBeast", plan["gameplay"]["unit"])

    def test_apply_plan_runs_optional_galaxy_preflight(self):
        import vibe_editor
        with tempfile.TemporaryDirectory() as td:
            fake = Path(td) / "fake_compiler.py"
            fake.write_text("import json\n"
                            "print(json.dumps({'ok': True, 'verified': True,"
                            " 'errors': [], 'warnings': []}))\n", encoding="utf-8")
            plan = vibe_editor.plan_from_brief(self.TD_BRIEF, name="PreflightTD")
            plan["galaxy_preflight"] = {
                "mode": "warn",
                "compiler": [sys.executable, str(fake)],
            }
            out = Path(td) / "preflight.SC2Map"
            result = vibe_editor.apply_plan(plan, out, force=True)
            self.assertEqual("passed", result["galaxy_preflight"]["status"])
            self.assertIn("galaxy_preflight:passed", result["operations"])

    def test_apply_plan_dry_run_does_not_write(self):
        import vibe_editor
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "dryrun.SC2Map"
            plan = vibe_editor.plan_from_brief(self.TD_BRIEF, name="DryRunTD")
            result = vibe_editor.apply_plan(plan, out, force=True, dry_run=True)
            self.assertTrue(result["dry_run"])
            self.assertFalse(result["written"])
            self.assertFalse(out.exists())
            self.assertTrue(result["sha256"])
            self.assertFalse(list(Path(td).glob("*.dryrun-*")))

    def test_verify_plan_trigger_graph_mode(self):
        import time
        import vibe_editor

        def bank(sections):
            return {"found": True, "file": "VibeTriggerProbe.SC2Bank",
                    "mtime": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "sections": {"wave": sections}}

        added = bank({"tick": {"int": "1"}, "actionCount": {"int": "1"},
                      "markCount": {"int": "1"}, "token": {"int": "20261225"}})
        removed = bank({"tick": {"int": "1"}, "markCount": {"int": "1"}})
        with tempfile.TemporaryDirectory() as td:
            map_path = Path(td) / "probe.SC2Map"
            map_path.write_bytes(SOURCE.read_bytes())
            with patch.object(vibe_editor, "_run_cli", return_value={
                    "verdict": "已进图",
                    "tries": [{"verdict": "已进图", "bank": added},
                              {"verdict": "已进图", "bank": added}]}):
                result = vibe_editor.verify_plan(
                    map_path, bank="VibeTriggerProbe", tries=2,
                    acceptance={"mode": "trigger_graph", "section": "wave",
                                "min_action": 1, "min_marker": 1,
                                "expect_token": 20261225})
            self.assertTrue(result["passed"])
            checks = {item["name"]: item for item in result["checks"]}
            self.assertTrue(checks["bank_fresh_each_load"]["ok"])
            self.assertTrue(checks["triggerAction"]["ok"])
            self.assertTrue(checks["triggerToken"]["ok"])
            self.assertTrue(checks["triggerMarker"]["ok"])
            with patch.object(vibe_editor, "_run_cli", return_value={
                    "verdict": "已进图",
                    "tries": [{"verdict": "已进图", "bank": removed},
                              {"verdict": "已进图", "bank": removed}]}):
                result = vibe_editor.verify_plan(
                    map_path, bank="VibeTriggerProbe", tries=2,
                    acceptance={"mode": "trigger_graph", "section": "wave",
                                "max_action": 0, "min_marker": 1})
            self.assertTrue(result["passed"])
            checks = {item["name"]: item for item in result["checks"]}
            self.assertTrue(checks["triggerActionRemoved"]["ok"])
            self.assertIsNone(checks["triggerAction"]["value"])
            self.assertTrue(checks["triggerMarker"]["ok"])

    def test_plan_from_brief_explicit_mode(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief("做一个守家游戏", mode="tower_defense")
        self.assertEqual("tower_defense", plan["mode"])
        plan = vibe_editor.plan_from_brief("做一个星际酒馆", mode="tavern")
        self.assertEqual("tavern", plan["mode"])
        with self.assertRaises(ValueError):
            vibe_editor.plan_from_brief("做一个游戏", mode="unknown_mode")

    def test_verify_plan_ui_mode(self):
        import time
        import vibe_editor
        bank = {"found": True, "file": "VibeUIProbe.SC2Bank",
                "mtime": time.strftime("%Y-%m-%d %H:%M:%S"),
                "sections": {"ui": {
                    "dialog": {"int": "1"}, "controls": {"int": "5"},
                    "buttons": {"int": "2"}, "labels": {"int": "2"},
                    "boardRows": {"int": "3"}, "textTags": {"int": "2"}}}}
        with tempfile.TemporaryDirectory() as td:
            map_path = Path(td) / "ui-probe.SC2Map"
            map_path.write_bytes(SOURCE.read_bytes())
            with patch.object(vibe_editor, "_run_cli", return_value={
                    "verdict": "已进图",
                    "tries": [{"verdict": "已进图", "bank": bank},
                              {"verdict": "已进图", "bank": bank}]}):
                result = vibe_editor.verify_plan(
                    map_path, bank="VibeUIProbe", tries=2,
                    acceptance={"mode": "ui", "section": "ui",
                                "min_controls": 5, "min_buttons": 2,
                                "min_labels": 2, "min_board_rows": 3,
                                "min_text_tags": 2, "require_tick": False})
            self.assertTrue(result["passed"])
            checks = {item["name"]: item for item in result["checks"]}
            self.assertTrue(checks["uiDialog"]["ok"])
            self.assertTrue(checks["uiControls"]["ok"])
            self.assertTrue(checks["uiBoardRows"]["ok"])
            self.assertTrue(checks["uiTextTags"]["ok"])

    def test_verify_plan_terrain_mode(self):
        import time
        import vibe_editor
        bank = {"found": True, "file": "VibeTerrainProbe.SC2Bank",
                "mtime": time.strftime("%Y-%m-%d %H:%M:%S"),
                "sections": {"terrain": {
                    "tick": {"int": "1"}, "ground": {"int": "2240"},
                    "cliff": {"int": "2"}, "texture": {"string": "CharDirt"}}}}
        with tempfile.TemporaryDirectory() as td:
            map_path = Path(td) / "terrain-probe.SC2Map"
            map_path.write_bytes(SOURCE.read_bytes())
            with patch.object(vibe_editor, "_run_cli", return_value={
                    "verdict": "已进图",
                    "tries": [{"verdict": "已进图", "bank": bank},
                              {"verdict": "已进图", "bank": bank}]}):
                result = vibe_editor.verify_plan(
                    map_path, bank="VibeTerrainProbe", tries=2,
                    acceptance={"mode": "terrain", "section": "terrain",
                                "min_ground": 2200, "max_ground": 2300,
                                "expect_cliff": 2,
                                "expect_texture": "CharDirt"})
            self.assertTrue(result["passed"])
            checks = {item["name"]: item for item in result["checks"]}
            self.assertTrue(checks["terrainGround"]["ok"])
            self.assertTrue(checks["terrainGroundMax"]["ok"])
            self.assertTrue(checks["terrainCliff"]["ok"])
            self.assertTrue(checks["terrainTexture"]["ok"])

    def test_apply_plan_backup_and_rollback(self):
        import vibe_editor
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "backup.SC2Map"
            plan = vibe_editor.plan_from_brief(self.TD_BRIEF, name="BackupTD")
            first = vibe_editor.apply_plan(plan, out, force=True)
            first_sha = first["sha256"]
            second = vibe_editor.apply_plan(plan, out, force=True, backup=True)
            self.assertIsNotNone(second["backup"])
            backup = Path(second["backup"])
            self.assertTrue(backup.is_file())
            self.assertEqual(first_sha, hashlib.sha256(backup.read_bytes()).hexdigest())
            restored = vibe_editor.restore_backup(backup, out)
            self.assertEqual(first_sha, restored["sha256"])

    def test_plan_from_brief_parses_core_fields(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        self.assertEqual("wave_defense", plan["mode"])
        self.assertEqual(2, plan["players"])
        self.assertEqual(8, plan["gameplay"]["waves"])
        self.assertEqual(120, plan["gameplay"]["income_per_wave"])
        self.assertEqual("Vibe Wave Defense", plan["lobby"]["name"])
        self.assertEqual("char-detail", plan["atmosphere"]["preset"])
        self.assertTrue(any("光照" in item for item in plan["warnings"]))
        solo = vibe_editor.plan_from_brief("做一个单人虫族生存，8 波，每波 80 矿")
        self.assertEqual(1, solo["players"])
        self.assertEqual(8, solo["gameplay"]["waves"])

    def test_generate_script_has_no_placeholders_and_locals_first(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        script = vibe_editor.generate_script(plan)
        self.assertNotIn("@@", script)
        self.assertIn("const int VD_MAX_WAVES = 8;", script)
        self.assertIn("const int VD_INCOME = 120;", script)
        self.assertIn("int i;\n    int count;", script)
        self.assertIn('BankLoad("VibeWaveDefense", 1)', script)

    def test_apply_plan_builds_valid_map(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "vibe.SC2Map"
            result = vibe_editor.apply_plan(plan, out)
            self.assertTrue(out.is_file())
            self.assertEqual(["new:base5", "mapscript:wave_defense",
                              "atmosphere:char-detail"], result["operations"])
            self.assertEqual("ok", result["validation"]["attributes"])
            self.assertTrue(Path(result["script_file"]).is_file())
            import atmosphere
            info = atmosphere.atmosphere_info(out)
            self.assertEqual("Vibe Wave Defense", info["metadata"]["name"])
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy").decode("utf-8")
            self.assertIn("VD_MAX_WAVES = 8", script)

    def test_iterate_plan_updates_waves_scale_and_speed(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        result = vibe_editor.iterate_plan(plan, "敌人更多，节奏更快，改成 12 波")
        updated = result["plan"]
        self.assertEqual(12, updated["gameplay"]["waves"])
        self.assertEqual(2, updated["gameplay"]["enemy_scale"])
        self.assertEqual(4, updated["gameplay"]["wave_seconds"])
        self.assertIn("waves=12", result["changes"])

    def test_tower_defense_plan_and_script(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.TD_BRIEF)
        self.assertEqual("tower_defense", plan["mode"])
        self.assertEqual(1, plan["players"])
        self.assertEqual(6, plan["gameplay"]["waves"])
        self.assertEqual(3, plan["gameplay"]["towers"])
        self.assertEqual(20, plan["gameplay"]["lives"])
        self.assertEqual(10, plan["gameplay"]["enemy_hp_growth"])
        self.assertEqual(20, plan["gameplay"]["kill_bounty"])
        self.assertEqual(0, plan["gameplay"]["auto_build_wave"])
        self.assertEqual(3, plan["acceptance"]["min_towers"])
        self.assertEqual(1, plan["acceptance"]["min_text_tags"])
        self.assertEqual("normal", plan["gameplay"]["difficulty"])
        self.assertEqual(2, plan["acceptance"]["difficulty"])
        self.assertEqual(10, plan["acceptance"]["expected_hp_growth"])
        self.assertEqual(1, plan["acceptance"]["expected_enemy_scale"])
        self.assertEqual(500, plan["acceptance"]["expected_start_minerals"])
        self.assertEqual("PhotonCannon", plan["gameplay"]["tower_unit"])
        self.assertEqual("VibeTowerDefense", plan["script"]["bank"])
        self.assertEqual("tower_defense", plan["script"]["generator"])
        script = vibe_editor.generate_script(plan)
        self.assertNotIn("@@", script)
        self.assertIn("const int TD_START_LIVES = 20;", script)
        self.assertIn("const int TD_TOWER_COUNT = 3;", script)
        self.assertIn("const int TD_HP_GROWTH = 10;", script)
        self.assertIn("const int TD_BOUNTY = 20;", script)
        self.assertIn("const int TD_BUILD_COST = 100;", script)
        self.assertIn("UnitSetPropertyFixed(u, c_unitPropLifeMax, hp);", script)
        self.assertIn("PlayerModifyPropertyInt(TD_PLAYER, c_playerPropMinerals", script)
        self.assertIn("TextTagCreate", script)
        self.assertIn('"textTags"', script)
        self.assertIn("bool tdBuildAt()", script)
        self.assertIn("SoundPlayForPlayer", script)
        self.assertIn("UI_BnetError", script)

        self.assertIn("bool tdUpgradeLast()", script)
        self.assertIn("bool tdSellLast()", script)
        self.assertIn("struct gs_TowerData", script)
        self.assertIn('"SpineCrawler"', script)
        self.assertIn('"PlanetaryFortress"', script)
        self.assertIn("BoardCreate(2, 6", script)
        self.assertIn("BoardItemSetText", script)
        self.assertIn("typeMask", script)
        self.assertIn("dialog", script.lower())
        self.assertIn("tdApplyDifficulty", script)
        self.assertIn('StringToText("Choose Difficulty")', script)
        self.assertIn("const int TD_DEFAULT_DIFFICULTY = 2;", script)
        self.assertIn("const int TD_DIFF_AUTO_TICK = 4;", script)
        self.assertIn("const int TD_DIFF_EASY_HP = 5;", script)
        self.assertIn("const int TD_DIFF_NORMAL_HP = 10;", script)
        self.assertIn("const int TD_DIFF_HARD_HP = 20;", script)
        self.assertIn("DialogCreate(360, 280", script)
        self.assertIn('TriggerCreate("tdBuildHandler")', script)
        self.assertIn("gv_enemies = UnitGroupEmpty();", script)
        # UnitCreate(count, type, flags, player, ...)：玩家在第 4 位，不能写回第 1 位
        self.assertIn('UnitCreate(1, "Zergling", c_unitCreateIgnorePlacement, TD_ENEMY_PLAYER,', script)
        self.assertIn('UnitCreate(1, "PhotonCannon", c_unitCreateIgnorePlacement, TD_PLAYER,', script)
        self.assertIn('BankLoad("VibeTowerDefense", 1)', script)

    def test_tower_defense_plan_parses_scaling_and_bounty(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "做一个星际塔防，5 波，2 座塔，15 点生命，每波血量成长 25，击杀奖励 35，第 3 波自动补塔")
        self.assertEqual(25, plan["gameplay"]["enemy_hp_growth"])
        self.assertEqual(35, plan["gameplay"]["kill_bounty"])
        self.assertEqual(3, plan["gameplay"]["auto_build_wave"])
        self.assertEqual(3, plan["acceptance"]["min_towers"])

    def test_tower_defense_three_types_and_auto_upgrade_sell(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "做一个单人星际塔防，4 波，3 座塔，三种塔，第 2 波自动升级，第 3 波自动卖塔")
        gameplay = plan["gameplay"]
        self.assertEqual(["PhotonCannon", "SpineCrawler", "PlanetaryFortress"],
                         gameplay["tower_types"])
        self.assertEqual(2, gameplay["auto_upgrade_wave"])
        self.assertEqual(3, gameplay["auto_sell_wave"])
        self.assertEqual(1, plan["acceptance"]["min_upgrades"])
        self.assertEqual(1, plan["acceptance"]["min_sold"])
        self.assertEqual(3, plan["acceptance"]["min_types"])
        self.assertEqual(2, plan["acceptance"]["min_towers"])
        script = vibe_editor.generate_script(plan)
        self.assertIn('UnitCreate(1, "SpineCrawler"', script)
        self.assertIn('UnitCreate(1, "PlanetaryFortress"', script)
        self.assertIn("gv_towerType[1] = 1;", script)
        self.assertIn("gv_towerType[2] = 2;", script)
        self.assertIn("const int TD_AUTO_UPGRADE_WAVE = 2;", script)
        self.assertIn("const int TD_AUTO_SELL_WAVE = 3;", script)

    def test_tower_defense_difficulty_mapping_and_iterate(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.TD_BRIEF + "，困难难度")
        self.assertEqual("hard", plan["gameplay"]["difficulty"])
        self.assertEqual(3, plan["acceptance"]["difficulty"])
        self.assertEqual(20, plan["acceptance"]["expected_hp_growth"])
        self.assertEqual(2, plan["acceptance"]["expected_enemy_scale"])
        self.assertEqual(350, plan["acceptance"]["expected_start_minerals"])
        script = vibe_editor.generate_script(plan)
        self.assertIn("const int TD_DEFAULT_DIFFICULTY = 3;", script)
        self.assertIn("const int TD_DIFF_HARD_SCALE = 2;", script)
        result = vibe_editor.iterate_plan(plan, "难度改成简单")
        updated = result["plan"]
        self.assertEqual("easy", updated["gameplay"]["difficulty"])
        self.assertEqual(1, updated["acceptance"]["difficulty"])
        self.assertEqual(5, updated["acceptance"]["expected_hp_growth"])
        self.assertEqual(1, updated["acceptance"]["expected_enemy_scale"])
        self.assertEqual(700, updated["acceptance"]["expected_start_minerals"])
        self.assertIn("difficulty=easy", result["changes"])
        fast = vibe_editor.plan_from_brief("单人塔防，每 2 秒一波，3 座塔")
        fast_script = vibe_editor.generate_script(fast)
        self.assertIn("const int TD_DIFF_AUTO_TICK = 1;", fast_script)

    def test_tower_defense_iterate_towers_and_lives(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.TD_BRIEF)
        result = vibe_editor.iterate_plan(
            plan, "再加两座塔，生命改成 30，敌人更多，血量成长 15，击杀奖励 40，第 3 波自动补塔")
        updated = result["plan"]
        self.assertEqual(5, updated["gameplay"]["towers"])
        self.assertEqual(30, updated["gameplay"]["lives"])
        self.assertEqual(2, updated["gameplay"]["enemy_scale"])
        self.assertEqual(15, updated["gameplay"]["enemy_hp_growth"])
        self.assertEqual(40, updated["gameplay"]["kill_bounty"])
        self.assertEqual(3, updated["gameplay"]["auto_build_wave"])
        self.assertEqual(6, updated["acceptance"]["min_towers"])
        self.assertIn("towers=5", result["changes"])
        self.assertIn("lives=30", result["changes"])
        self.assertIn("enemy_hp_growth=15", result["changes"])
        self.assertIn("kill_bounty=40", result["changes"])
        self.assertIn("auto_build_wave=3", result["changes"])

    def test_tower_defense_apply_builds_map(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.TD_BRIEF)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "td.SC2Map"
            result = vibe_editor.apply_plan(plan, out)
            self.assertTrue(out.is_file())
            self.assertEqual(["new:base5", "mapscript:tower_defense",
                              "atmosphere:char-detail"], result["operations"])
            self.assertEqual("ok", result["validation"]["attributes"])
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy").decode("utf-8")
            self.assertIn("UnitGroupEmpty", script)
            self.assertIn("PhotonCannon", script)

    def test_vibe_mcp_plan_tool(self):
        server = HERE.parent / "plugins" / "sc2-vibe" / "server.py"
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                "name": "sc2_vibe_plan",
                "arguments": {"brief": self.BRIEF}}},
        ]
        proc = subprocess.run([sys.executable, str(server)],
                              input="\n".join(json.dumps(item) for item in requests) + "\n",
                              capture_output=True, text=True, encoding="utf-8", env=_python_env(), timeout=60)
        self.assertEqual(0, proc.returncode)
        responses = {item["id"]: item for item in
                     (json.loads(line) for line in proc.stdout.splitlines() if line.strip())}
        result = responses[2]["result"]
        self.assertFalse(result["isError"])
        plan = json.loads(result["content"][0]["text"])
        self.assertEqual(8, plan["gameplay"]["waves"])


class SingleUnitTests(unittest.TestCase):
    BRIEF = "做一个单一兵种作战，机枪，90 秒内，每 4 秒出兵，标题叫 Single Unit Lab"

    def test_plan_from_brief(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        self.assertEqual("single_unit", plan["mode"])
        self.assertEqual("Marine", plan["gameplay"]["unit"])
        self.assertEqual(4, plan["gameplay"]["spawn_seconds"])
        self.assertEqual(90, plan["gameplay"]["max_seconds"])
        self.assertEqual("VibeSingleUnit", plan["script"]["bank"])
        self.assertEqual("single_unit", plan["script"]["generator"])
        self.assertEqual(1, plan["gameplay"]["mode_id"])
        self.assertEqual(1, plan["acceptance"]["min_mode"])
        self.assertEqual(1, plan["acceptance"]["mode_picked"])
        self.assertEqual(3, plan["acceptance"]["min_bans"])
        self.assertEqual(1, plan["acceptance"]["min_choice"])
        self.assertEqual(3, plan["acceptance"]["min_spawns"])
        self.assertEqual(1, plan["acceptance"]["min_ally_spawns"])
        self.assertEqual(0, plan["acceptance"]["min_gas"])
        self.assertEqual(1, plan["acceptance"]["min_gas_earned"])
        self.assertEqual(1, plan["acceptance"]["min_win_points"])
        self.assertEqual(1, plan["acceptance"]["min_towers_lost_b"])
        self.assertEqual(1, plan["acceptance"]["min_captures"])
        self.assertEqual(2, plan["acceptance"]["min_income_level"])
        self.assertEqual(0, plan["acceptance"]["min_bosses_spawned"])
        self.assertEqual(1, plan["acceptance"]["min_text_tags"])
        self.assertEqual(3, plan["gameplay"]["capture_points"])
        self.assertEqual(150, plan["gameplay"]["boss_seconds"])
        self.assertEqual(1200, plan["gameplay"]["boss_hp"])
        self.assertEqual(30, plan["gameplay"]["artifact_cost"])
        self.assertEqual(0, plan["acceptance"]["min_artifact_casts"])
        self.assertEqual(10, plan["acceptance"]["min_leaderboard_rows"])
        self.assertEqual(1, plan["acceptance"]["min_leaderboard_top"])

    def test_script_has_pick_spawn_and_cores(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        script = vibe_editor.generate_script(plan)
        self.assertNotIn("@@", script)
        self.assertIn('BankLoad("VibeSingleUnit", 1)', script)
        self.assertIn("void suPick(int idx)", script)
        self.assertIn("void suSpawnPlayer()", script)
        self.assertIn("void suSpawnAlly()", script)
        self.assertIn("const int SU_ALLY = 2;", script)
        self.assertIn("const int SU_ALLY4 = 7;", script)
        self.assertIn("const int SU_TEAM_A = 1;", script)
        self.assertIn("const int SU_TEAM_TOWERS = 4;", script)
        self.assertIn("suSpawnEnemyFor(SU_ENEMY5", script)
        self.assertIn('UnitCreate(1, "CommandCenter"', script)
        self.assertIn('UnitCreate(1, "PhotonCannon"', script)
        self.assertIn("const int SU_DEFAULT_CHOICE = 0;", script)
        self.assertIn("const int SU_DEFAULT_MODE = 1;", script)
        self.assertIn("void suPickMode(int idx)", script)
        self.assertIn("void suApplyBans()", script)
        self.assertIn("gv_banned[3] = 1;", script)
        self.assertIn("Select Mode (5)", script)
        self.assertIn('"bans"', script)
        self.assertIn("suPlayerSpawnInterval()", script)
        self.assertIn("const int SU_SPAWN_SECONDS = 4;", script)
        self.assertIn("const int SU_TOWERS = 6;", script)
        self.assertIn("const int SU_BOSS_SECONDS = 150;", script)
        self.assertIn("const int SU_BOSS_HP = 1200;", script)
        self.assertIn("void suSpawnBoss()", script)
        self.assertIn("unit suSpawnBossAt(int hp, fixed x, fixed y)", script)
        self.assertIn("gv_bossWave += 1;", script)
        self.assertIn("gv_boss2", script)
        self.assertIn("gv_bossSpawnX", script)
        self.assertIn('"bossSpawnX"', script)
        self.assertIn("SU_BOSS_HP / 10", script)
        self.assertIn("TextTagCreate", script)
        self.assertIn('"textTags"', script)
        self.assertIn('UnitCreate(1, "Ultralisk"', script)
        self.assertIn("gv_bossKills += 1;", script)
        self.assertIn('UnitCreate(1, "XelNagaTower"', script)
        self.assertIn("void suUpdateTowers()", script)
        self.assertIn("UnitSetOwner(u, SU_PLAYER, true)", script)
        self.assertIn("void suIncomeUpgrade()", script)
        self.assertIn("int gv_winPoints", script)
        self.assertIn("BoardCreate(2, 17", script)
        self.assertIn("const int SU_ARTIFACT_COST = 30;", script)
        self.assertIn("void suArtifactCast(int kind)", script)
        self.assertIn("void suArtifactAuto()", script)
        self.assertIn("gv_btnArtifact[2]", script)
        self.assertIn('"artifactCasts"', script)
        self.assertIn('"artifactEnergy"', script)
        self.assertIn("const int SU_SURRENDER_AFTER = 0;", script)
        self.assertIn("void suSurrender()", script)
        self.assertIn("gv_btnSurrender", script)
        self.assertIn("void suShowSurrender()", script)
        self.assertIn("gv_btnSurrenderYes", script)
        self.assertIn("SoundPlayForPlayer", script)
        self.assertIn("UI_Pickup_Equipment", script)
        self.assertIn("void suUpdateLeaderboard()", script)
        self.assertIn("void suSortLeaderboard()", script)
        self.assertIn("BoardCreate(2, 11", script)
        self.assertIn("EventUnitDamageSourcePlayer()", script)
        self.assertIn('"leaderboardRows"', script)

    def test_apply_builds_map(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "single.SC2Map"
            result = vibe_editor.apply_plan(plan, out)
            self.assertTrue(out.is_file())
            self.assertEqual(["new:base5", "mapscript:single_unit",
                              "atmosphere:char-detail"], result["operations"])
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy").decode("utf-8")
            self.assertIn("VibeSingleUnit", script)
            self.assertIn("suOrderNearest", script)

    def test_iterate_unit_and_spawn(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        result = vibe_editor.iterate_plan(plan, "兵种换成小狗，每 3 秒出兵")
        updated = result["plan"]
        self.assertEqual("Zergling", updated["gameplay"]["unit"])
        self.assertEqual(3, updated["gameplay"]["spawn_seconds"])
        self.assertEqual(2, updated["acceptance"]["min_choice"])
        self.assertIn("unit=Zergling", result["changes"])
        self.assertIn("spawn_seconds=3", result["changes"])

    def test_mode_from_brief_and_iterate(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "做一个单一兵种作战，机枪，经济模式，90 秒内，每 4 秒出兵")
        self.assertEqual(3, plan["gameplay"]["mode_id"])
        self.assertEqual(3, plan["acceptance"]["min_mode"])
        updated = vibe_editor.iterate_plan(plan, "改成快攻模式")["plan"]
        self.assertEqual(2, updated["gameplay"]["mode_id"])
        self.assertEqual(2, updated["acceptance"]["min_mode"])
        boss = vibe_editor.plan_from_brief(
            "做一个单一兵种，机枪，Boss 模式，180 秒内")
        self.assertEqual(5, boss["gameplay"]["mode_id"])

    def test_unit_data_plan_and_apply(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "做一个单一兵种，机枪，UnitData 生命改成 120")
        self.assertIn("gamedata", plan)
        self.assertEqual(4, len(plan["gamedata"]["operations"]))
        self.assertTrue(plan["acceptance"]["gamedata"])
        self.assertEqual(120, plan["acceptance"]["unit_base_life"])
        explicit = vibe_editor.plan_from_brief(
            "做一个单一兵种，机枪", gamedata=plan["gamedata"])
        self.assertEqual(4, len(explicit["gamedata"]["operations"]))
        self.assertTrue(explicit["acceptance"]["gamedata"])
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "unitdata.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:4", result["operations"])
            self.assertTrue(any(op.startswith("gamedata_mod:") for op in result["operations"]))
            self.assertEqual("ok", result["validation"]["unit_data"])
            self.assertEqual(4, result["validation"]["gamedata_operations"])
            with AgentMapEditor(out) as editor:
                root = ET.fromstring(editor.read(UNIT_DATA))
                marine = root.find("CUnit[@id='Marine']")
                self.assertIsNotNone(marine)
                self.assertEqual("120", marine.find("LifeMax").get("value"))
                includes = ET.fromstring(editor.read(r"Base.SC2Data\GameData.xml"))
                self.assertEqual("GameData/UnitData.xml",
                                 includes.find("Catalog").get("path"))
            mod = result["gamedata_mod"]
            self.assertTrue(Path(mod["folder"]).is_dir())
            self.assertIn("AgentVibe_unitdata.SC2Components", mod["folder"])
            mod_marine = ET.fromstring(
                (Path(mod["folder"]) / "Base.SC2Data/GameData/UnitData.xml").read_text(
                    encoding="utf-8")).find("CUnit[@id='Marine']")
            self.assertEqual("120", mod_marine.find("LifeMax").get("value"))

    def test_custom_unit_plan_and_apply(self):
        import vibe_editor
        brief = ("设计一个自定义单位：雷兽身上挂载虚空舰，生命 1500，"
                 "技能是 Prism Beam，造成 80 伤害，射程 9，冷却 5 秒")
        plan = vibe_editor.plan_from_brief(brief)
        self.assertEqual("custom_unit", plan["mode"])
        self.assertEqual("AgentVoidBeast", plan["custom_unit"]["id"])
        self.assertEqual("Ultralisk", plan["custom_unit"]["parent"])
        self.assertEqual("VoidRay", plan["custom_unit"]["attach_model"])
        self.assertEqual("actor", plan["custom_unit"]["mount_mode"])
        self.assertEqual(80, plan["custom_unit"]["ability"]["damage"])
        self.assertEqual(6, len(plan["gamedata"]["operations"]))
        self.assertEqual(0, plan["acceptance"]["min_mount"])
        self.assertIn("custom_unit_design",
                      [item["id"] for item in plan["ui_features"]])
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "custom.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("mapscript:custom_unit", result["operations"])
            self.assertIn("gamedata:6", result["operations"])
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy").decode("utf-8")
                self.assertIn("AgentVoidBeastPrismBeam", script)
                self.assertIn("c_unitPropCurrent", script)
                self.assertIn("unit gv_mount;", script)
                self.assertNotIn('UnitCreate(1, "VoidRay"', script)
                self.assertIn("UnitSetPosition(gv_mount", script)
                self.assertIn('"mount"', script)
                unit = ET.fromstring(editor.read(UNIT_DATA)).find(
                    "CUnit[@id='AgentVoidBeast']")
                self.assertEqual("Ultralisk", unit.get("parent"))
                self.assertEqual("1500", unit.find("LifeMax").get("value"))
                actor_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\ActorData.xml"))
                actor = actor_root.find("CActorUnit[@id='AgentVoidBeast']")
                self.assertEqual("Ultralisk", actor.find("Model").get("value"))
                mount = actor_root.find("CActorModel[@id='AgentVoidBeastMount']")
                self.assertEqual("ModelAddition", mount.get("parent"))
                self.assertEqual("VoidRay", mount.find("Model").get("value"))
                self.assertEqual("_Unit", mount.find("Host").get("Subject"))
                self.assertIn("SOpAttachOverhead",
                              mount.find("HostSiteOps").get("Ops"))
                self.assertEqual("UnitBirth.AgentVoidBeast",
                                 mount.find("On").get("Terms"))
            folder = Path(result["gamedata_mod"]["folder"])
            self.assertTrue((folder / "Base.SC2Data/GameData/ActorData.xml").is_file())
            self.assertTrue((folder / "Base.SC2Data/GameData/EffectData.xml").is_file())

    def test_coop_mission_plan_and_apply(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "做一个合作任务，湮灭快车，Mengsk，普通难度")
        self.assertEqual("coop_commander", plan["mode"])
        self.assertEqual("mengsk", plan["gameplay"]["commander_key"])
        self.assertEqual(1, plan["gameplay"]["mission"])
        self.assertEqual(2, plan["gameplay"]["difficulty"])
        self.assertEqual(1, plan["acceptance"]["min_phase"])
        self.assertEqual(1, plan["acceptance"]["min_narrative"])
        self.assertEqual(1, plan["acceptance"]["min_trains_destroyed"])
        self.assertEqual(4, plan["gameplay"]["topbar_slots"])
        self.assertTrue(plan["gameplay"]["topbar_charges"])
        self.assertEqual("Terran", plan["gameplay"]["topbar_template"])
        self.assertTrue(plan["gameplay"]["select_ui"]["fullscreen"])
        self.assertEqual(3, len(plan["gameplay"]["commanders"]))
        self.assertEqual(4, plan["gameplay"]["kit_slots"])
        self.assertEqual("Gary Orb",
                         plan["gameplay"]["commanders"][1]["abilities"][0]["name"])
        self.assertEqual("Shredder Grenade",
                         plan["gameplay"]["commanders"][2]["abilities"][0]["name"])
        self.assertFalse(any("Dialog 模拟" in w for w in plan["warnings"]))
        script = vibe_editor.generate_script(plan)
        self.assertIn("TRANSMISSION", script)
        self.assertIn("ccCheckTrains", script)
        self.assertIn("ARTANIS", script)
        self.assertIn("ccPickCommander(1)", script)
        self.assertIn("ccPickDifficulty(2)", script)
        self.assertIn("ccOpenSelectScreen", script)
        self.assertIn("DialogSetFullscreen", script)
        self.assertIn("ccConfirmSelect", script)
        self.assertIn("ccKitSummary", script)
        self.assertIn("AgentCoopCasterStetmann", script)
        stet = vibe_editor.plan_from_brief(
            "做一个合作任务，湮灭快车，Stetmann，普通难度")
        stet_script = vibe_editor.generate_script(stet)
        self.assertIn("ccPickCommander(2)", stet_script)
        self.assertIn("ZergCasterPanelTemplate", stet_script)
        self.assertEqual("Zerg", stet["gameplay"]["topbar_template"])
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "coop_mission.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("mapscript:coop_commander", result["operations"])
            self.assertIn("dependency:coop_ui", result["operations"])
            self.assertIn("gamedata:6", result["operations"])
            with AgentMapEditor(out) as editor:
                map_script = editor.read("MapScript.galaxy").decode("utf-8")
                self.assertIn("gv_transDlg", map_script)
                self.assertIn("ccTrainTimer", map_script)
                self.assertIn("ccOpenNativeTopBar", map_script)
                self.assertIn("TerranCasterPanelTemplate", map_script)
                self.assertIn("TerranGlobalCommandPanelTemplate", map_script)
                self.assertIn("UI_TerranCastingPanel.SC2Cutscene", map_script)
                self.assertIn("ZergCasterPanelTemplate", map_script)
                self.assertIn("ZergGlobalCommandPanelTemplate", map_script)
                self.assertIn("UI_ZergCastingPanel.SC2Cutscene", map_script)
                self.assertIn("gv_commander == 2", map_script)
                self.assertIn("DialogControlSetPositionRelative", map_script)
                self.assertIn('"LoopStart"', map_script)
                self.assertIn("CoopGlobalCaster", editor.read(
                    r"Base.SC2Data\GameData\UnitData.xml").decode("utf-8"))
                self.assertIn("AgentCoopMengskSummon", editor.read(
                    r"Base.SC2Data\GameData\AbilData.xml").decode("utf-8"))
                abil_xml = editor.read(
                    r"Base.SC2Data\GameData\AbilData.xml").decode("utf-8")
                self.assertIn("AgentCoopMengskBunker", abil_xml)
                self.assertIn("AgentCoopMengskBunkerCharge", abil_xml)
                self.assertIn("AgentCoopTychusNuke", abil_xml)
                self.assertIn("AgentCoopStetmannSummon", abil_xml)
                self.assertIn("AgentCoopMengskBunkerCharge", abil_xml)
                self.assertIn("<CountMax value=\"2\"/>", abil_xml)
                unit_xml = editor.read(
                    r"Base.SC2Data\GameData\UnitData.xml").decode("utf-8")
                self.assertIn('Column="3"', unit_xml)
                self.assertIn("AgentCoopCasterMengsk", unit_xml)
                self.assertIn("AgentCoopCasterStetmann", unit_xml)
                self.assertIn("AgentCoopCasterTychus", unit_xml)
                button_xml = editor.read(
                    r"Base.SC2Data\GameData\ButtonData.xml").decode("utf-8")
                self.assertIn("AgentCoopMengskBunkerButton", button_xml)
                self.assertIn("AgentCoopTychusBunkerButton", button_xml)
                self.assertIn("ccCastBunker", map_script)
                self.assertIn("gv_bunkerCasts", map_script)
                self.assertIn("ccCastSummon", map_script)
                deps = [item["raw"] for item in editor.document_info()["dependencies"]]
                self.assertTrue(any("StarCoop.SC2Mod" in raw for raw in deps), deps)
                self.assertFalse(any("Liberty" in raw for raw in deps), deps)
                self.assertEqual("ok", editor.validate()["bet"])
                self.assertTrue(any(offset > 32767
                                    for offset, _, _, _ in editor.map.blocks))

    def test_coop_custom_commander_plan_and_script(self):
        import vibe_editor
        spec = {
            "key": "vesper", "name": "Vesper", "resource": "Aether",
            "resource_start": 60, "resource_max": 100, "resource_regen": 3,
            "blurb": "Original Aether engineer.", "units": ["Zealot", "Stalker", "Immortal"],
            "color": "Terran",
            "abilities": [
                {"slot": 0, "id": "VesperLance", "name": "Aether Lance", "hotkey": "Q",
                 "cost": 30, "cooldown": 9, "damage": 420},
                {"slot": 1, "id": "VesperCadre", "name": "Wraith Cadre", "hotkey": "W",
                 "cost": 45, "cooldown": 18, "spawn": "Stalker", "spawn_count": 4},
                {"slot": 2, "id": "VesperStarfall", "name": "Starfall", "hotkey": "E",
                 "cost": 75, "cooldown": 40, "damage": 1100},
                {"slot": 3, "id": "VesperAegis", "name": "Aegis Bastion", "hotkey": "R",
                 "cost": 35, "cooldown": 28, "spawn": "PhotonCannon", "spawn_count": 1},
            ],
        }
        plan = vibe_editor.plan_from_brief(
            "做一个合作任务，湮灭快车，Vesper，普通难度，等级成长，三项精通各 3 点，威望 1",
            custom_commander=spec)
        self.assertEqual("coop_commander", plan["mode"])
        self.assertEqual("runtime", plan["template"])
        self.assertEqual(4, plan["gameplay"]["commander"])
        self.assertEqual(4, plan["gameplay"]["select_ui"]["tiles"])
        self.assertEqual("Vesper", plan["gameplay"]["commanders"][3]["name"])
        script = vibe_editor.generate_script(plan)
        self.assertIn('gv_cmdName[3] = "Vesper";', script)
        self.assertIn('gv_resName[3] = "Aether";', script)
        self.assertIn('gv_casterName[3] = "AgentCoopCasterVesper";', script)
        self.assertIn('gv_unitT0[3] = "Zealot";', script)
        self.assertIn('gv_kitAbil[12] = "AgentCoopVesperLance";', script)
        gamedata = json.dumps(plan["gamedata"], ensure_ascii=False)
        self.assertIn("AgentCoopCasterVesper", gamedata)
        self.assertIn("AgentCoopVesperLance", gamedata)
        self.assertIn("AgentCoopVesperAegis", gamedata)

    def test_coop_commander_progression_data(self):
        import vibe_editor
        brief = ("做一个合作任务，蒙斯克，15 级成长，每 3 秒升一级，"
                 "精通各 3 点，威望 2")
        plan = vibe_editor.plan_from_brief(brief)
        self.assertEqual("coop_commander", plan["mode"])
        prog = plan["gameplay"]["progression"]
        self.assertTrue(prog["enabled"])
        self.assertEqual(15, prog["max_level"])
        self.assertEqual(3, prog["level_seconds"])
        self.assertEqual(3, prog["mastery_damage"])
        self.assertEqual(3, prog["mastery_cooldown"])
        self.assertEqual(3, prog["mastery_resource"])
        self.assertEqual(2, prog["prestige"])
        self.assertEqual(15, plan["acceptance"]["min_commander_level"])
        self.assertEqual(5, plan["acceptance"]["min_perks"])
        self.assertEqual(9, plan["acceptance"]["min_mastery_points"])
        self.assertEqual(1, plan["acceptance"]["min_prestige"])
        self.assertEqual(2, plan["acceptance"]["expected_prestige"])
        script = vibe_editor.generate_script(plan)
        for token in ("CC_PROG_ENABLED = 1", "CC_PROG_MAX_LEVEL = 15",
                      "CC_PROG_LEVEL_SECONDS = 3", "CC_PROG_PRESTIGE = 2",
                      "ccProgApplyMasteries", "ccProgApplyPrestige",
                      "UserDataInstanceCount(\"AgentCommanderPerks\")",
                      "UserDataInstanceCount(\"AgentCommanderPrestiges\")",
                      "TechTreeUpgradeCount(CC_PLAYER",
                      "levelUpgradeActual", "masteryDamageActual"):
            self.assertIn(token, script)
        default = vibe_editor.plan_from_brief(
            "做一个合作任务，湮灭快车，Mengsk，普通难度")
        self.assertFalse(default["gameplay"]["progression"]["enabled"])
        self.assertNotIn("CC_PROG_ENABLED = 1",
                         vibe_editor.generate_script(default))
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "coop_progression.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:8", result["operations"])
            with AgentMapEditor(out) as editor:
                user = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\UserData.xml"))
                self.assertEqual(4, len(user.find(
                    "CUser[@id='AgentCommanders']").findall("Instances")))
                self.assertEqual(16, len(user.find(
                    "CUser[@id='AgentCommanderPerks']").findall("Instances")))
                self.assertEqual(10, len(user.find(
                    "CUser[@id='AgentCommanderMasteries']").findall(
                        "Instances")))
                self.assertEqual(10, len(user.find(
                    "CUser[@id='AgentCommanderPrestiges']").findall(
                        "Instances")))
                upgrades = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\UpgradeData.xml"))
                self.assertEqual(33, len(upgrades.findall("CUpgrade")))
                level = upgrades.find(
                    "CUpgrade[@id='AgentCoopMengskLevel']")
                self.assertEqual("15", level.find("MaxLevel").get("value"))
                self.assertEqual(2, len(level.findall("EffectArray")))
                mastery = upgrades.find(
                    "CUpgrade[@id='AgentCoopMengskMasteryCooldown']")
                self.assertEqual("Subtract",
                                 mastery.find("EffectArray").get("Operation"))
                prestige = upgrades.find(
                    "CUpgrade[@id='AgentCoopMengskPrestigeDamage']")
                self.assertEqual("200", prestige.find(
                    "EffectArray").get("Value"))
                includes = editor.read(
                    r"Base.SC2Data\GameData.xml").decode("utf-8")
                self.assertIn("GameData/UserData.xml", includes)
                self.assertIn("GameData/UpgradeData.xml", includes)

    def test_custom_unit_asset_recipe(self):
        import custom_unit_editor
        spec = {
            "id": "AgentAssetBeast", "parent": "Ultralisk",
            "model_path": "Assets/Models/HeroBeast.m3",
            "portrait": "Assets\\Portraits\\HeroBeastPortrait.m3",
            "icon": "Assets/Textures/btn-hero.dds",
            "scale": 1.5,
            "skills": [{"type": "damage", "damage": 60}],
        }
        ops = custom_unit_editor.gamedata_operations(spec)["operations"]
        members = [item["member"] for item in ops]
        self.assertIn(r"Base.SC2Data\GameData\ModelData.xml", members)
        model_op = next(item for item in ops
                        if item["member"].endswith("ModelData.xml"))
        model_root = ET.fromstring(model_op["text"])
        model = model_root.find("CModel[@id='AgentAssetBeast']")
        self.assertEqual(r"Assets\Models\HeroBeast.m3", model.find("Model").get("value"))
        self.assertEqual("1.500000,1.500000,1.500000",
                         model.find("ScaleMax").get("value"))
        self.assertIsNotNone(model_root.find("CModel[@id='AgentAssetBeastPortrait']"))
        actor_op = next(item for item in ops
                        if item["member"].endswith("ActorData.xml"))
        actor = ET.fromstring(actor_op["text"]).find(
            "CActorUnit[@id='AgentAssetBeast']")
        self.assertEqual("AgentAssetBeast", actor.find("Model").get("value"))
        self.assertEqual("AgentAssetBeastPortrait",
                         actor.find("PortraitModel").get("value"))
        self.assertEqual(r"Assets\Textures\btn-hero.dds",
                         actor.find("UnitIcon").get("value"))
        includes = next(item["text"] for item in ops
                        if item["member"].endswith("GameData.xml"))
        self.assertIn("GameData/ModelData.xml", includes)
        brief = ("设计一个雷兽，模型是 Assets/Models/HeroBeast.m3，"
                 "放大 1.5 倍，技能是范围伤害")
        parsed = custom_unit_editor.spec_from_brief(brief)
        self.assertEqual(r"Assets\Models\HeroBeast.m3", parsed["model_path"])
        self.assertEqual(1.5, parsed["scale"])
        with self.assertRaisesRegex(ValueError, "model_path"):
            custom_unit_editor.normalize_spec({"model_path": "C:\\bad.m3"})

    def test_custom_unit_rider_fallback(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "设计一个自定义单位：雷兽身上挂载虚空舰",
            custom_unit={"id": "AgentRiderBeast", "parent": "Ultralisk",
                         "model": "Ultralisk", "attach_model": "VoidRay",
                         "mount_mode": "rider"})
        self.assertEqual("rider", plan["custom_unit"]["mount_mode"])
        self.assertEqual(1, plan["acceptance"]["min_mount"])
        script = vibe_editor.generate_script(plan)
        self.assertIn('UnitCreate(1, "VoidRay"', script)
        self.assertIn("UnitSetPosition(gv_mount", script)

    def test_custom_unit_audio_plan_and_apply(self):
        import vibe_editor
        brief = ("设计一个自定义单位：雷兽身上挂载虚空舰，生命 1500，"
                 "技能是 Prism Beam，造成 80 伤害，射程 9，冷却 5 秒，"
                 "施放时播放自定义音效")
        plan = vibe_editor.plan_from_brief(brief)
        self.assertEqual("AgentVoidBeastCast", plan["custom_unit"]["sound"]["id"])
        self.assertEqual(8, len(plan["gamedata"]["operations"]))
        self.assertEqual(1, plan["acceptance"]["min_sound_calls"])
        self.assertEqual(1, plan["acceptance"]["min_cooldown"])
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "custom_audio.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("mapscript:custom_unit", result["operations"])
            self.assertIn("gamedata:6", result["operations"])
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy").decode("utf-8")
                self.assertIn('gv_skillSound[0] = "AgentVoidBeastCast"', script)
                self.assertIn("SoundLink(gv_skillSound[i]", script)
                self.assertIn("gv_soundCalls", script)
                self.assertIn("UnitSelect(gv_hero, CU_PLAYER, true)", script)
                self.assertIn("UnitAbilityGetCooldown", script)
                self.assertIn('"cooldownMax"', script)
                members = editor.members
                self.assertNotIn(r"Base.SC2Data\GameData\SoundData.xml", members)
                self.assertFalse(any(m.startswith("Assets\\Sounds\\") for m in members))
                unit = ET.fromstring(editor.read(UNIT_DATA)).find(
                    "CUnit[@id='AgentVoidBeast']")
                layout = unit.find("CardLayouts/LayoutButtons[@Row='1'][@Column='1']")
                self.assertEqual("AgentVoidBeastPrismBeamButton", layout.get("Face"))
                self.assertEqual("AgentVoidBeastPrismBeam,Execute", layout.get("AbilCmd"))
                ability = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\AbilData.xml")).find(
                    "CAbilEffectTarget[@id='AgentVoidBeastPrismBeam']")
                self.assertEqual("AgentVoidBeastPrismBeamCD",
                                 ability.find("CooldownArray").get("Link"))
                button = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\ButtonData.xml")).find(
                    "CButton[@id='AgentVoidBeastPrismBeamButton']")
                self.assertIn("prismaticbeam", button.find("Icon").get("value"))
            folder = Path(result["gamedata_mod"]["folder"])
            self.assertTrue((folder / "Base.SC2Data/GameData/SoundData.xml").is_file())
            wav = folder / "Assets/Sounds/AgentVoidBeastCast.wav"
            self.assertTrue(wav.is_file())
            self.assertEqual(b"RIFF", wav.read_bytes()[:4])

    def test_custom_unit_multi_skill_kit(self):
        import vibe_editor
        spec = {
            "id": "AgentKitBeast", "parent": "Ultralisk", "model": "Ultralisk",
            "life": 1800, "attach_model": "VoidRay", "mount_mode": "actor",
            "skills": [
                {"id": "AgentKitBeam", "name": "Prism Beam", "type": "damage",
                 "damage": 80, "cooldown": 4},
                {"id": "AgentKitNova", "name": "Void Nova", "type": "aoe",
                 "damage": 60, "radius": 3, "cooldown": 6},
                {"id": "AgentKitDrop", "name": "Void Drop", "type": "summon",
                 "summon_unit": "VoidRay", "spawn_count": 2, "cooldown": 8},
                {"id": "AgentKitMend", "name": "Nano Mend", "type": "heal",
                 "heal": 300, "cooldown": 5},
            ],
        }
        plan = vibe_editor.plan_from_brief(
            "设计一个四技能自定义单位", custom_unit=spec)
        self.assertEqual("custom_unit", plan["mode"])
        self.assertEqual(4, len(plan["gameplay"]["skills"]))
        self.assertEqual("aoe", plan["gameplay"]["skills"][1]["type"])
        self.assertEqual(1, plan["acceptance"]["min_summoned"])
        self.assertEqual(1, plan["acceptance"]["min_heal"])
        self.assertEqual(4, plan["acceptance"]["min_skills"])
        script = vibe_editor.generate_script(plan)
        self.assertIn('gv_skillAbil[3] = "AgentKitMend"', script)
        self.assertIn("cuTryCast", script)
        self.assertIn("EventUnitCreatedUnit", script)
        self.assertIn("UnitAbilityGetCooldown", script)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "kit.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:6", result["operations"])
            with AgentMapEditor(out) as editor:
                unit = ET.fromstring(editor.read(UNIT_DATA)).find(
                    "CUnit[@id='AgentKitBeast']")
                abilities = unit.findall("AbilArray")
                self.assertEqual("AgentKitMend", abilities[-1].get("Link"))
                self.assertEqual("7", abilities[-1].get("index"))
                slots = {(item.get("Row"), item.get("Column"))
                         for item in unit.findall("CardLayouts/LayoutButtons")}
                self.assertTrue({("1", "1"), ("1", "2"),
                                 ("1", "3"), ("2", "0")} <= slots)
                abil_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\AbilData.xml"))
                self.assertIsNotNone(abil_root.find(
                    "CAbilEffectInstant[@id='AgentKitMend']"))
                self.assertIsNotNone(abil_root.find(
                    "CAbilEffectTarget[@id='AgentKitNova']"))
                self.assertIsNotNone(abil_root.find(
                    "CAbilEffectTarget[@id='AgentKitDrop']"))
                effect_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\EffectData.xml"))
                area = effect_root.find("CEffectEnumArea[@id='AgentKitNovaSearch']")
                self.assertEqual("3.000", area.find("AreaArray").get("Radius"))
                creates = [item for item in effect_root.findall("CEffectCreateUnit")
                           if (item.get("id") or "").startswith("AgentKitDropCreate")]
                self.assertEqual(2, len(creates))
                self.assertEqual("VoidRay", creates[0].find("SpawnUnit").get("value"))
                heal = effect_root.find("CEffectModifyUnit[@id='AgentKitMendHeal']")
                self.assertEqual("300", heal.find("VitalArray/Change").get("value"))
                buttons = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\ButtonData.xml"))
                names = ("AgentKitBeam", "AgentKitNova",
                         "AgentKitDrop", "AgentKitMend")
                for index, hotkey in enumerate(("Q", "W", "E", "R")):
                    button = buttons.find(
                        "CButton[@id='%sButton']" % names[index])
                    self.assertEqual(hotkey, button.find("Hotkey").get("value"))

    def test_custom_unit_control_skills(self):
        import vibe_editor
        spec = {
            "id": "AgentCtrlBeast", "parent": "Ultralisk", "model": "Ultralisk",
            "life": 1800, "mount_mode": "actor",
            "skills": [
                {"id": "AgentCtrlBeam", "name": "Prism Beam", "type": "damage",
                 "damage": 70, "cooldown": 4},
                {"id": "AgentCtrlSnare", "name": "Gravity Snare", "type": "slow",
                 "duration": 10, "cooldown": 6},
                {"id": "AgentCtrlStun", "name": "Void Stun", "type": "stun",
                 "duration": 10, "cooldown": 8},
                {"id": "AgentCtrlMend", "name": "Nano Mend", "type": "heal",
                 "heal": 200, "cooldown": 5},
            ],
        }
        plan = vibe_editor.plan_from_brief(
            "设计一个带减速和眩晕的单位", custom_unit=spec)
        self.assertEqual(1, plan["acceptance"]["min_slow"])
        self.assertEqual(1, plan["acceptance"]["min_stun"])
        script = vibe_editor.generate_script(plan)
        self.assertIn('gv_skillBuff[1] = "AgentCtrlSnareBuff"', script)
        self.assertIn('gv_skillBuff[2] = "AgentCtrlStunBuff"', script)
        self.assertIn("UnitBehaviorCount", script)
        self.assertIn("gv_slowed", script)
        self.assertIn("gv_stunned", script)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "ctrl.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:7", result["operations"])
            with AgentMapEditor(out) as editor:
                behavior_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\BehaviorData.xml"))
                slow = behavior_root.find(
                    "CBehaviorBuff[@id='AgentCtrlSnareBuff']")
                self.assertEqual("0.5",
                                 slow.find("Modification").get("MoveSpeedMultiplier"))
                self.assertEqual("10.000", slow.find("Duration").get("value"))
                stun = behavior_root.find(
                    "CBehaviorBuff[@id='AgentCtrlStunBuff']")
                self.assertEqual("1", stun.find(
                    "Modification/StateFlags[@index='Stun']").get("value"))
                effect_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\EffectData.xml"))
                for aid in ("AgentCtrlSnareApply", "AgentCtrlStunApply"):
                    applied = effect_root.find(
                        "CEffectApplyBehavior[@id='%s']" % aid)
                    self.assertIsNotNone(applied)
                abil_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\AbilData.xml"))
                for aid in ("AgentCtrlSnare", "AgentCtrlStun"):
                    abil = abil_root.find(
                        "CAbilEffectTarget[@id='%s']" % aid)
                    self.assertEqual("Negative",
                                     abil.find("Alignment").get("value"))

    def test_custom_unit_upgrade(self):
        import vibe_editor
        spec = {
            "id": "AgentUpgradeBeast", "parent": "Ultralisk", "model": "Ultralisk",
            "life": 1800,
            "skills": [
                {"id": "AgentUpgradeBeam", "name": "Prism Beam",
                 "type": "damage", "damage": 100, "cooldown": 1},
                {"id": "AgentUpgradeSnare", "name": "Gravity Snare",
                 "type": "slow", "duration": 6, "cooldown": 6},
            ],
            "upgrade": {"id": "AgentUpgradeBeastUpgrade",
                        "name": "Overcharge Matrix",
                        "damage_bonus": 900, "at_seconds": 20},
        }
        detected = vibe_editor.custom_unit_editor.spec_from_brief(
            "设计一个单位，雷兽，20 秒后升级伤害增加 900")
        self.assertIsNotNone(detected)
        self.assertEqual(900, detected["upgrade"]["damage_bonus"])
        self.assertEqual(20, detected["upgrade"]["at_seconds"])
        plan = vibe_editor.plan_from_brief(
            "设计一个带升级的自定义单位", custom_unit=spec)
        self.assertEqual("AgentUpgradeBeastUpgrade",
                         plan["gameplay"]["upgrade"]["id"])
        self.assertEqual(1, plan["acceptance"]["min_upgraded"])
        self.assertEqual(900, plan["acceptance"]["min_post_upgrade_damage"])
        script = vibe_editor.generate_script(plan)
        self.assertIn(
            'TechTreeUpgradeAddLevel(CU_PLAYER, "AgentUpgradeBeastUpgrade", 1)',
            script)
        self.assertIn("SYSTEM UPGRADE", script)
        self.assertIn("Overcharge Matrix +900 DMG", script)
        self.assertIn("gv_postUpgradeDamage", script)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "upgrade.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:8", result["operations"])
            with AgentMapEditor(out) as editor:
                upgrade_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\UpgradeData.xml"))
                upgrade = upgrade_root.find(
                    "CUpgrade[@id='AgentUpgradeBeastUpgrade']")
                self.assertIsNotNone(upgrade)
                bonus = upgrade.find("EffectArray")
                self.assertEqual("Effect,AgentUpgradeBeamDamage,Amount",
                                 bonus.get("Reference"))
                self.assertEqual("900", bonus.get("Value"))
                includes = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData.xml"))
                paths = [item.get("path") for item in includes.findall("Catalog")]
                self.assertIn("GameData/UpgradeData.xml", paths)
                self.assertIn("GameData/BehaviorData.xml", paths)

    def test_custom_unit_buff_skills(self):
        import vibe_editor
        spec = {
            "id": "AgentBuffBeast", "parent": "Ultralisk", "model": "Ultralisk",
            "life": 1800,
            "skills": [
                {"id": "AgentBuffBeam", "name": "Prism Beam",
                 "type": "damage", "damage": 90, "cooldown": 3},
                {"id": "AgentBuffShield", "name": "Void Barrier",
                 "type": "shield", "shield": 300, "duration": 12,
                 "cooldown": 8},
                {"id": "AgentBuffHaste", "name": "Chrono Surge",
                 "type": "haste", "multiplier": 1.5, "duration": 12,
                 "cooldown": 8},
                {"id": "AgentBuffLeech", "name": "Vampiric Edge",
                 "type": "lifesteal", "duration": 12, "cooldown": 8},
            ],
        }
        detected = vibe_editor.custom_unit_editor.spec_from_brief(
            "设计一个单位，雷兽，带 300 点护盾")
        self.assertEqual("shield", detected["skills"][0]["type"])
        self.assertEqual(300, detected["skills"][0]["shield"])
        plan = vibe_editor.plan_from_brief(
            "设计一个带护盾攻速吸血的单位", custom_unit=spec)
        self.assertEqual(1, plan["acceptance"]["min_shield"])
        self.assertEqual(1, plan["acceptance"]["min_haste"])
        self.assertEqual(1, plan["acceptance"]["min_leech"])
        self.assertEqual(1, plan["acceptance"]["min_heal"])
        script = vibe_editor.generate_script(plan)
        for token in ("gv_shielded", "gv_hasted", "gv_leeched",
                      "c_unitPropShields", "BoardCreate(2, 16"):
            self.assertIn(token, script)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "buff.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:7", result["operations"])
            with AgentMapEditor(out) as editor:
                behavior_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\BehaviorData.xml"))
                shield = behavior_root.find(
                    "CBehaviorBuff[@id='AgentBuffShieldBuff']")
                modification = shield.find("Modification")
                self.assertEqual("300", modification.find(
                    "VitalMaxArray[@index='Shields']").get("value"))
                self.assertEqual("Positive", shield.find(
                    "Alignment").get("value"))
                haste = behavior_root.find(
                    "CBehaviorBuff[@id='AgentBuffHasteBuff']")
                self.assertEqual("1.500", haste.find(
                    "Modification").get("AttackSpeedMultiplier"))
                leech = behavior_root.find(
                    "CBehaviorBuff[@id='AgentBuffLeechBuff']")
                self.assertEqual("0.3", leech.find(
                    "Modification/VitalDamageLeechArray[@index='Life']"
                    "/KindArray[@index='Spell']").get("value"))
                effect_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\EffectData.xml"))
                for aid in ("AgentBuffShieldApply", "AgentBuffHasteApply",
                            "AgentBuffLeechApply"):
                    applied = effect_root.find(
                        "CEffectApplyBehavior[@id='%s']" % aid)
                    self.assertEqual("Caster",
                                     applied.find("WhichUnit").get("Value"))
                abil_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\AbilData.xml"))
                for aid in ("AgentBuffShield", "AgentBuffHaste",
                            "AgentBuffLeech"):
                    self.assertIsNotNone(abil_root.find(
                        "CAbilEffectInstant[@id='%s']" % aid))

    def test_custom_unit_brief_designs_kit(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "设计一个单位，雷兽，发射光束造成伤害，命中后爆炸，并减速敌人，还能眩晕")
        self.assertEqual("custom_unit", plan["mode"])
        types = [skill["type"] for skill in plan["gameplay"]["skills"]]
        self.assertEqual(["damage", "aoe", "slow", "stun"], types)
        self.assertEqual(4, plan["acceptance"]["min_skills"])
        self.assertEqual(1, plan["acceptance"]["min_slow"])
        self.assertEqual(1, plan["acceptance"]["min_stun"])
        mounted = vibe_editor.plan_from_brief(
            "设计一个单位，雷兽，背着大和，带护盾")
        self.assertEqual("Battlecruiser",
                         mounted["gameplay"]["attach_model"])
        self.assertEqual("AgentMountBeast", mounted["gameplay"]["unit"])
        self.assertEqual(["shield"],
                         [skill["type"]
                          for skill in mounted["gameplay"]["skills"]])

    def test_custom_unit_dot_and_skill_audio(self):
        import vibe_editor
        spec = {
            "id": "AgentDotBeast", "parent": "Ultralisk", "model": "Ultralisk",
            "life": 1500,
            "skills": [
                {"id": "AgentDotBurn", "name": "Acid Burn", "type": "dot",
                 "damage": 40, "duration": 10, "cooldown": 10, "sound": True},
                {"id": "AgentDotShield", "name": "Void Barrier",
                 "type": "shield", "shield": 300, "duration": 8,
                 "cooldown": 8,
                 "sound": {"id": "AgentDotShieldCast",
                           "file": "Assets\\Sounds\\AgentDotShieldCast.wav"}},
            ],
        }
        detected = vibe_editor.custom_unit_editor.spec_from_brief(
            "设计一个单位，雷兽，持续伤害和护盾，每个技能有自己的音效")
        self.assertEqual(["dot", "shield"],
                         [skill["type"] for skill in detected["skills"]])
        self.assertTrue(all(skill.get("sound")
                            for skill in detected["skills"]))
        plan = vibe_editor.plan_from_brief(
            "设计一个持续伤害单位，每个技能独立音效", custom_unit=spec)
        self.assertEqual(1, plan["acceptance"]["min_dotted"])
        self.assertEqual(3, plan["acceptance"]["min_dot_ticks"])
        self.assertEqual(2, plan["acceptance"]["min_skill_sounds"])
        self.assertEqual([0, 1], plan["acceptance"]["sound_skills"])
        script = vibe_editor.generate_script(plan)
        for token in ('gv_skillSound[0] = "AgentDotBurnCast"',
                      'gv_skillSound[1] = "AgentDotShieldCast"',
                      "SoundLink(gv_skillSound[i]", "gv_dotted",
                      "gv_dotTicks", "gv_skillSoundCalls"):
            self.assertIn(token, script)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "dot.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:7", result["operations"])
            with AgentMapEditor(out) as editor:
                behavior_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\BehaviorData.xml"))
                dot = behavior_root.find(
                    "CBehaviorBuff[@id='AgentDotBurnBuff']")
                self.assertEqual("1.000",
                                 dot.find("Period").get("value"))
                self.assertEqual("AgentDotBurnTick",
                                 dot.find("PeriodicEffect").get("value"))
                self.assertEqual("10.000",
                                 dot.find("Duration").get("value"))
                effect_root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\EffectData.xml"))
                tick = effect_root.find("CEffectDamage[@id='AgentDotBurnTick']")
                self.assertEqual("40", tick.find("Amount").get("value"))
            folder = Path(result["gamedata_mod"]["folder"])
            sound_root = ET.fromstring(
                (folder / "Base.SC2Data/GameData/SoundData.xml")
                .read_text(encoding="utf-8"))
            ids = {item.get("id") for item in sound_root.findall("CSound")}
            self.assertEqual({"AgentDotBurnCast", "AgentDotShieldCast"}, ids)
            for name in ("AgentDotBurnCast", "AgentDotShieldCast"):
                wav = folder / ("Assets/Sounds/%s.wav" % name)
                self.assertTrue(wav.is_file())
                self.assertEqual(b"RIFF", wav.read_bytes()[:4])

    def test_custom_unit_missile_visual(self):
        import vibe_editor
        spec = {
            "id": "AgentMissileBeast", "parent": "Ultralisk",
            "model": "Ultralisk", "life": 1500,
            "skills": [
                {"id": "AgentMissileBeam", "name": "Prism Missile",
                 "type": "damage", "damage": 100, "cooldown": 5,
                 "visual": "missile"},
            ],
        }
        detected = vibe_editor.custom_unit_editor.spec_from_brief(
            "设计一个单位，雷兽，发射导弹造成伤害")
        self.assertEqual("missile", detected["skills"][0]["visual"])
        plan = vibe_editor.plan_from_brief(
            "设计一个导弹单位", custom_unit=spec)
        self.assertEqual(1, plan["acceptance"]["min_missiles"])
        script = vibe_editor.generate_script(plan)
        self.assertIn("gv_missiles", script)
        self.assertIn('t == "CycloneMissile"', script)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "missile.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:6", result["operations"])
            with AgentMapEditor(out) as editor:
                root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\EffectData.xml"))
                missile = root.find(
                    "CEffectLaunchMissile[@id='AgentMissileBeamLM']")
                self.assertEqual("CycloneMissile",
                                 missile.find("AmmoUnit").get("value"))
                self.assertEqual("CycloneMissileLeft",
                                 missile.find("Movers").get("Link"))
                self.assertEqual("AgentMissileBeamDamage",
                                 missile.find("ImpactEffect").get("value"))

    def test_custom_unit_upgrade_stats(self):
        import vibe_editor
        spec = {
            "id": "AgentStatsBeast", "parent": "Ultralisk", "model": "Ultralisk",
            "life": 1800,
            "skills": [
                {"id": "AgentStatsBeam", "name": "Prism Beam",
                 "type": "damage", "damage": 100, "cooldown": 5},
            ],
            "upgrade": {"id": "AgentStatsBeastUpgrade", "name": "War Frame",
                        "damage_bonus": 100, "cooldown_delta": 3,
                        "life_bonus": 500, "armor_bonus": 2,
                        "at_seconds": 15},
        }
        detected = vibe_editor.custom_unit_editor.spec_from_brief(
            "设计一个单位，雷兽，升级后伤害增加 200，冷却减少 2 秒，生命增加 400")
        self.assertEqual(200, detected["upgrade"]["damage_bonus"])
        self.assertEqual(2, detected["upgrade"]["cooldown_delta"])
        self.assertEqual(400, detected["upgrade"]["life_bonus"])
        plan = vibe_editor.plan_from_brief(
            "设计一个全属性升级的单位", custom_unit=spec)
        self.assertEqual(500, plan["acceptance"]["min_life_upgrade"])
        self.assertEqual(1, plan["acceptance"]["min_cooldown_drop"])
        script = vibe_editor.generate_script(plan)
        for token in ("gv_lifeMaxBefore", "gv_lifeMaxAfter",
                      "gv_cooldownBefore", "gv_cooldownAfter",
                      "gv_skill0CastTick",
                      "War Frame +100 DMG -3s CD +500 HP +2 ARM"):
            self.assertIn(token, script)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "stats.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(plan, out)
            self.assertIn("gamedata:7", result["operations"])
            with AgentMapEditor(out) as editor:
                root = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\UpgradeData.xml"))
                refs = root.findall(
                    "CUpgrade[@id='AgentStatsBeastUpgrade']/EffectArray")
                self.assertEqual(4, len(refs))
                self.assertEqual("Subtract", refs[1].get("Operation"))
                self.assertEqual(
                    "Abil,AgentStatsBeam,Cost[0].Cooldown.TimeUse",
                    refs[1].get("Reference"))
                self.assertEqual("3", refs[1].get("Value"))
                self.assertEqual("Unit,AgentStatsBeast,LifeMax",
                                 refs[2].get("Reference"))
                self.assertEqual("500", refs[2].get("Value"))
                self.assertEqual("Unit,AgentStatsBeast,LifeArmorLevel",
                                 refs[3].get("Reference"))
                self.assertEqual("2", refs[3].get("Value"))

    def test_custom_unit_brief_natural_phrasing(self):
        import vibe_editor
        editor = vibe_editor.custom_unit_editor
        cases = {
            "来一个雷兽": ("AgentUltralisk", ["damage"]),
            "给我设计一个不朽者": ("AgentImmortal", ["damage"]),
            "帮我做一个会放毒的单位": ("AgentCustomUnit", ["dot"]),
            "设计一个带护盾和加速的单位": ("AgentCustomUnit",
                                           ["shield", "haste"]),
            "做一个持续伤害单位，每个技能独立音效": ("AgentCustomUnit",
                                                       ["dot"]),
            "做一个收割者，20 秒后伤害增加 300，冷却减少 2 秒":
                ("AgentReaper", ["damage"]),
            "来个飞蛇，会吸血，生命增加 500": ("AgentViper",
                                               ["lifesteal"]),
        }
        for brief, (unit_id, kinds) in cases.items():
            spec = editor.spec_from_brief(brief)
            self.assertIsNotNone(spec, brief)
            self.assertEqual(unit_id, spec["id"], brief)
            self.assertEqual(kinds, [s["type"] for s in spec["skills"]],
                             brief)
        reaper = editor.spec_from_brief(
            "做一个收割者，20 秒后伤害增加 300，冷却减少 2 秒")
        self.assertEqual(300, reaper["upgrade"]["damage_bonus"])
        self.assertEqual(2, reaper["upgrade"]["cooldown_delta"])
        self.assertEqual(20, reaper["upgrade"]["at_seconds"])
        viper = editor.spec_from_brief("来个飞蛇，会吸血，生命增加 500")
        self.assertEqual(500, viper["upgrade"]["life_bonus"])
        plan = vibe_editor.plan_from_brief("来个飞蛇，会吸血，生命增加 500")
        self.assertEqual("custom_unit", plan["mode"])
        self.assertEqual(500, plan["acceptance"]["min_life_upgrade"])
        rich = ("给我设计一个新单位，雷兽上面趴着一只虚空舰，发射导弹，"
                "命中爆炸，还能减速，20 秒后伤害增加 200，每个技能都有自己的音效")
        spec = editor.spec_from_brief(rich)
        self.assertEqual("AgentVoidBeast", spec["id"])
        self.assertEqual("Ultralisk", spec["parent"])
        self.assertEqual("VoidRay", spec["attach_model"])
        self.assertEqual(["damage", "aoe", "slow"],
                         [s["type"] for s in spec["skills"]])
        self.assertEqual(["missile", "missile", "none"],
                         [s["visual"] for s in spec["skills"]])
        self.assertTrue(all(s["sound"] for s in spec["skills"]))
        self.assertEqual(200, spec["upgrade"]["damage_bonus"])
        self.assertEqual(20, spec["upgrade"]["at_seconds"])
        rich_plan = vibe_editor.plan_from_brief(rich)
        self.assertEqual("custom_unit", rich_plan["mode"])
        self.assertEqual(3, rich_plan["acceptance"]["min_skills"])
        self.assertEqual(2, rich_plan["acceptance"]["min_missiles"])
        self.assertEqual(1, rich_plan["acceptance"]["min_slow"])
        self.assertEqual(3, rich_plan["acceptance"]["min_skill_sounds"])
        self.assertEqual(200,
                         rich_plan["acceptance"]["min_post_upgrade_damage"])
        script = vibe_editor.generate_script(rich_plan)
        for token in ('gv_skillSound[0] = "AgentVoidBeastPrismBeamCast"',
                      'gv_skillSound[1] = "AgentVoidBeastNovaCast"',
                      'gv_skillSound[2] = "AgentVoidBeastSlowCast"',
                      'gv_skillCd[0] = 0', 'gv_skillCd[1] = 1',
                      'gv_skillCd[2] = 2', "+200 DMG"):
            self.assertIn(token, script)
        with tempfile.TemporaryDirectory() as td:
            mods_dir = Path(td) / "Mods"
            out = Path(td) / "rich.SC2Map"
            with patch.dict(os.environ, {"SC2_MODS_DIR": str(mods_dir)}):
                result = vibe_editor.apply_plan(rich_plan, out)
            self.assertIn("gamedata:8", result["operations"])
            with AgentMapEditor(out) as editor:
                effects = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\EffectData.xml"))
                launches = effects.findall("CEffectLaunchMissile")
                self.assertEqual(2, len(launches))
                behaviors = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\BehaviorData.xml"))
                slow = behaviors.find(
                    "CBehaviorBuff[@id='AgentVoidBeastSlowBuff']")
                mult = slow.find("Modification")
                self.assertEqual("0.5",
                                 mult.get("MoveSpeedMultiplier"))
                upgrades = ET.fromstring(editor.read(
                    r"Base.SC2Data\GameData\UpgradeData.xml"))
                upgrade = upgrades.find(
                    "CUpgrade[@id='AgentVoidBeastUpgrade']")
                self.assertIsNotNone(upgrade)

    def test_surrender_plan_and_script(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief("做一个单一兵种，机枪，8 秒后自动投降")
        self.assertEqual(8, plan["gameplay"]["surrender_after"])
        self.assertTrue(plan["acceptance"]["surrender_only"])
        script = vibe_editor.generate_script(plan)
        self.assertIn("const int SU_SURRENDER_AFTER = 8;", script)
        self.assertIn("void suSurrender()", script)
        self.assertIn('"surrendered"', script)


class TavernTests(unittest.TestCase):
    BRIEF = ("做一个星际酒馆，6 回合，40 点生命，准备 6 秒，战斗 6 秒，"
             "标题叫 Vibe Tavern")

    def test_plan_from_brief(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        self.assertEqual("tavern", plan["mode"])
        self.assertEqual(6, plan["gameplay"]["rounds"])
        self.assertEqual(6, plan["gameplay"]["shop_seconds"])
        self.assertEqual(6, plan["gameplay"]["combat_seconds"])
        self.assertEqual(40, plan["gameplay"]["start_health"])
        self.assertEqual(1, plan["gameplay"]["auto_play"])
        self.assertEqual(1, plan["gameplay"]["hero"])
        self.assertEqual("VibeTavern", plan["script"]["bank"])
        self.assertEqual("tavern", plan["script"]["generator"])
        self.assertEqual(3, plan["acceptance"]["min_round"])
        self.assertEqual(2, plan["acceptance"]["min_combats"])
        self.assertEqual(1, plan["acceptance"]["min_bonds"])
        self.assertEqual(2, plan["acceptance"]["min_board_units"])
        self.assertEqual(10, plan["acceptance"]["min_golden_pct"])
        self.assertEqual(1, plan["acceptance"]["min_attachments"])
        self.assertEqual(1, plan["acceptance"]["min_tasks_done"])
        self.assertEqual(1, plan["acceptance"]["min_card_upgrades"])
        self.assertEqual(1, plan["acceptance"]["min_upgrade_picks"])
        self.assertEqual(3, plan["acceptance"]["min_upgrade_offers"])
        self.assertEqual(1, plan["acceptance"]["min_text_tags"])
        self.assertEqual(7, plan["acceptance"]["min_leaderboard_rows"])
        self.assertEqual(1, plan["acceptance"]["min_gas"])
        self.assertEqual(1, plan["acceptance"]["hero"])
        self.assertEqual(1, plan["acceptance"]["hero_picked"])
        self.assertEqual(7, plan["gameplay"]["ai_count"])
        self.assertEqual(100, plan["gameplay"]["ai_health"])
        self.assertEqual(0, plan["gameplay"]["auto_tribe"])
        self.assertEqual(0, plan["acceptance"]["min_ai_eliminated"])
        self.assertEqual(5, plan["acceptance"]["min_opponent_changes"])
        self.assertEqual(1, plan["acceptance"]["min_tribe_summons"])
        self.assertEqual(0, plan["acceptance"]["min_protoss_summons"])
        self.assertEqual(1, plan["acceptance"]["min_hero_power_uses"])

    def test_script_has_shop_combat_and_cards(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        script = vibe_editor.generate_script(plan)
        self.assertNotIn("@@", script)
        self.assertIn('BankLoad("VibeTavern", 1)', script)
        self.assertIn("const int TV_MAX_ROUNDS = 6;", script)
        self.assertIn("const int TV_DEFAULT_HERO = 1;", script)
        self.assertIn("const int TV_AI_COUNT = 7;", script)
        self.assertIn("const int TV_AI_START_HEALTH = 100;", script)
        self.assertIn("const int TV_AUTO_TRIBE = 0;", script)
        self.assertIn("int tvNextOpponent()", script)
        self.assertIn("void tvDamageAi(int idx, int dmg)", script)
        self.assertIn("gv_opponentChanges += 1", script)
        self.assertIn("void tvSpawnTribeSummons()", script)
        self.assertIn("gv_tribeSummons += 1", script)
        self.assertIn("gv_swarmSummons += 1", script)
        self.assertIn("gv_terranGold += 3", script)
        self.assertIn("void tvHeroPower()", script)
        self.assertIn("gv_btnHeroPower", script)
        self.assertIn("bool tvBuySlot(int slot)", script)
        self.assertIn("void tvStartCombat()", script)
        self.assertIn('StringToText("Vibe Tavern")', script)
        self.assertIn('tvSetCard(0, "Marine", 1, 3, 5, 45, 1);', script)
        self.assertIn("const int TV_POOL = 244;", script)
        self.assertIn("gv_poolCount = TV_POOL;", script)
        self.assertIn("gv_tierStart[1] = 0;", script)
        self.assertIn("gv_tierCount[6] = 63;", script)
        self.assertIn("tvSetCount(0, 4);", script)
        self.assertIn("tvSetExtra(", script)
        self.assertIn("int tvBoardUnitCount()", script)
        self.assertIn('BankValueSetFromInt(b, "game", "goldenPct"', script)
        self.assertIn('BankValueSetFromInt(b, "game", "gas"', script)
        self.assertIn("gv_gas -= 1;", script)
        self.assertIn("int tvBondCount()", script)
        self.assertIn("void tvBuffPlayerUnits(int bonus)", script)
        self.assertIn("void tvPickHero(int hero)", script)
        self.assertIn('StringToText("Choose Hero")', script)
        self.assertIn('StringToText("Zagara")', script)
        self.assertIn('StringToText("Alarak")', script)
        self.assertIn("gv_heroSummonBonus += 2", script)
        self.assertIn("bool tvAttachLast()", script)
        self.assertIn("gv_btnAttach", script)
        self.assertIn("const int TV_SURRENDER_AFTER = 0;", script)
        self.assertIn("void tvSurrender()", script)
        self.assertIn("gv_btnSurrender", script)
        self.assertIn("void tvShowSurrender()", script)
        self.assertIn("gv_btnSurrenderYes", script)
        self.assertIn("SoundPlayForPlayer", script)
        self.assertIn("UI_Pickup_Equipment", script)
        self.assertIn('"surrendered"', script)
        self.assertIn("gv_buyTask >= 3", script)
        self.assertIn("void tvRollUpgrades()", script)
        self.assertIn("void tvPickUpgrade(int slot)", script)
        self.assertIn("gv_bonusHp += 10", script)
        self.assertIn("gv_bonusGold += 1", script)
        self.assertIn("gv_upgradePicks += 1", script)
        self.assertIn("gv_btnPool[0]", script)
        self.assertIn("TextTagCreate", script)
        self.assertIn('"textTags"', script)
        self.assertIn('"leaderboardRows"', script)
        self.assertIn("void tvUpdateLeaderboard()", script)
        self.assertIn("BoardCreate(2, 8", script)
        self.assertIn('"upgradeOffers"', script)
        self.assertIn('"upgradePicks"', script)
        self.assertIn('"bonusHp"', script)
        self.assertIn("BoardCreate(2, 31", script)

    def test_hero_from_brief_and_iterate(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "做一个星际酒馆，刀锋女王，6 回合，40 点生命")
        self.assertEqual(2, plan["gameplay"]["hero"])
        self.assertEqual(2, plan["acceptance"]["hero"])
        result = vibe_editor.iterate_plan(plan, "英雄换成阿塔尼斯")
        updated = result["plan"]
        self.assertEqual(3, updated["gameplay"]["hero"])
        self.assertEqual(3, updated["acceptance"]["hero"])
        self.assertIn("hero=3", result["changes"])
        plan = vibe_editor.plan_from_brief(
            "做一个星际酒馆，扎加拉，6 回合，40 点生命")
        self.assertEqual(5, plan["gameplay"]["hero"])
        result = vibe_editor.iterate_plan(plan, "英雄换成阿拉纳克")
        self.assertEqual(7, result["plan"]["gameplay"]["hero"])
        self.assertIn("hero=7", result["changes"])

    def test_surrender_plan_and_script(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief("做一个星际酒馆，6 回合，8 秒后自动投降")
        self.assertEqual(8, plan["gameplay"]["surrender_after"])
        self.assertTrue(plan["acceptance"]["surrender_only"])
        script = vibe_editor.generate_script(plan)
        self.assertIn("const int TV_SURRENDER_AFTER = 8;", script)
        self.assertIn("void tvSurrender()", script)
        self.assertIn('"surrendered"', script)

    def test_apply_builds_map(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "tavern.SC2Map"
            result = vibe_editor.apply_plan(plan, out)
            self.assertTrue(out.is_file())
            self.assertEqual(["new:base5", "mapscript:tavern",
                              "atmosphere:char-detail"], result["operations"])
            with AgentMapEditor(out) as editor:
                script = editor.read("MapScript.galaxy").decode("utf-8")
            self.assertIn("VibeTavern", script)
            self.assertIn("tvResolveCombat", script)

    def test_iterate_rounds_health_and_phases(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(self.BRIEF)
        result = vibe_editor.iterate_plan(
            plan, "改成 8 回合，生命改成 50，准备 8 秒，战斗 7 秒")
        updated = result["plan"]
        self.assertEqual(8, updated["gameplay"]["rounds"])
        self.assertEqual(50, updated["gameplay"]["start_health"])
        self.assertEqual(8, updated["gameplay"]["shop_seconds"])
        self.assertEqual(7, updated["gameplay"]["combat_seconds"])
        self.assertEqual(3, updated["acceptance"]["min_round"])
        self.assertEqual(2, updated["acceptance"]["min_combats"])
        self.assertIn("rounds=8", result["changes"])
        self.assertIn("start_health=50", result["changes"])


class ProbeScriptErrorTests(unittest.TestCase):
    """编译错误浮层识别：游戏会带着红字错误框进图，不能当成功。"""

    @staticmethod
    def _frame(fill, red_lines=0):
        try:
            from PIL import Image, ImageDraw
        except ImportError:  # pragma: no cover - 本机有 Pillow
            raise unittest.SkipTest("Pillow 未安装")
        im = Image.new("RGB", (1024, 768), fill)
        if red_lines:
            draw = ImageDraw.Draw(im)
            for i in range(red_lines):
                draw.rectangle((20, 20 + i * 18, 480, 28 + i * 18), fill=(220, 30, 30))
        return im

    def test_error_overlay_detected(self):
        sys.path.insert(0, str(HERE / "gui"))
        import ab_probe
        self.assertTrue(ab_probe.script_error(self._frame((18, 18, 18), red_lines=7)))

    def test_dark_frame_without_red_not_flagged(self):
        sys.path.insert(0, str(HERE / "gui"))
        import ab_probe
        self.assertFalse(ab_probe.script_error(self._frame((8, 8, 8))))

    def test_normal_hud_not_flagged(self):
        sys.path.insert(0, str(HERE / "gui"))
        import ab_probe
        self.assertFalse(ab_probe.script_error(self._frame((90, 88, 82))))

    def test_verdict_reports_script_error(self):
        import sc2_editor
        image = self._frame((18, 18, 18), red_lines=7)
        verdict, _, _ = sc2_editor._verdict(image)
        self.assertEqual(sc2_editor.VERDICT_SCRIPT, verdict)


class InstallerTests(unittest.TestCase):
    """install.py：dry-run 不写、配置合并幂等、原子写入、技能冲突不覆盖。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sc2-installer-"))
        self.links = []
        self.addCleanup(self._cleanup)
        import install as installer
        self.installer = installer

    def _cleanup(self):
        for link in reversed(self.links):
            if os.path.lexists(link):
                try:
                    os.rmdir(link)
                except OSError:
                    pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_skill(self, root, name):
        source = root / "plugins" / name.split("-editor")[0] / "skills" / name
        source.mkdir(parents=True, exist_ok=True)
        (source / "SKILL.md").write_text("---\nname: %s\n---\n" % name, encoding="utf-8")
        return source

    def test_merge_servers_is_idempotent(self):
        config = {"keep": True}
        entry = {"type": "stdio", "command": "python"}
        changes = self.installer.merge_servers(config, {"sc2-vibe": entry})
        self.assertEqual([("sc2-vibe", None, entry)], changes)
        self.assertEqual([], self.installer.merge_servers(config, {"sc2-vibe": entry}))

    def test_server_entry_uses_absolute_python_and_forward_slashes(self):
        entry = self.installer.server_entry(self.tmp, "sc2-vibe", sys.executable)
        self.assertEqual("stdio", entry["type"])
        self.assertTrue(entry["enabled"])
        self.assertTrue(entry["args"][0].endswith("plugins/sc2-vibe/server.py"))
        self.assertNotIn("\\", entry["args"][0])
        self.assertEqual(str(self.tmp).replace("\\", "/"), entry["env"]["SC2_PROJECT"])
        self.assertEqual("1", entry["env"]["PYTHONUNBUFFERED"])

    def test_write_json_backs_up_and_leaves_no_temp(self):
        path = self.tmp / "config.json"
        path.write_text('{"old": 1}\n', encoding="utf-8")
        backup = self.installer.write_json(path, {"new": 2})
        self.assertIsNotNone(backup)
        self.assertEqual({"old": 1}, json.loads(backup.read_text(encoding="utf-8")))
        self.assertEqual({"new": 2}, json.loads(path.read_text(encoding="utf-8")))
        self.assertEqual([], list(self.tmp.glob("*.tmp-sc2-*")))

    def test_write_json_failure_keeps_original(self):
        path = self.tmp / "config.json"
        path.write_text('{"old": 1}\n', encoding="utf-8")
        with patch.object(self.installer.os, "replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                self.installer.write_json(path, {"new": 2})
        self.assertEqual({"old": 1}, json.loads(path.read_text(encoding="utf-8")))
        self.assertEqual([], list(self.tmp.glob("*.tmp-sc2-*")))

    def test_skill_status_and_junction_readback(self):
        source = self._make_skill(self.tmp, "sc2-vibe-editor")
        target = self.tmp / "home" / ".zcode" / "skills" / "sc2-vibe-editor"
        self.assertEqual("new", self.installer.skill_status(source, target))
        self.installer.install_skill(source, target)
        self.links.append(target)
        self.assertEqual("linked", self.installer.skill_status(source, target))
        self.assertIn("sc2-vibe-editor", (target / "SKILL.md").read_text(encoding="utf-8"))

        real = self.tmp / "real-dir"
        real.mkdir()
        self.assertEqual("conflict-real-dir", self.installer.skill_status(source, real))
        with self.assertRaises(RuntimeError):
            self.installer.install_skill(source, real)

        other_source = self._make_skill(self.tmp / "other", "sc2-vibe-editor")
        other_target = self.tmp / "other-home" / "sc2-vibe-editor"
        self.installer.install_skill(other_source, other_target)
        self.links.append(other_target)
        self.assertEqual("conflict-other-link",
                         self.installer.skill_status(source, other_target))

    def test_sync_skill_reference_dry_run_then_copy(self):
        project = self.tmp / "proj"
        source = project / "references" / "arcade-patterns.md"
        source.parent.mkdir(parents=True)
        source.write_text("# patterns\n", encoding="utf-8")
        target = (project / "plugins" / "sc2-vibe" / "skills" / "sc2-vibe-editor"
                  / "references" / "arcade-patterns.md")
        self.assertIn("would copy", self.installer.sync_skill_reference(project, apply=False))
        self.assertFalse(target.exists())
        self.assertIn("copied", self.installer.sync_skill_reference(project, apply=True))
        self.assertEqual(source.read_bytes(), target.read_bytes())
        self.assertIn("up-to-date", self.installer.sync_skill_reference(project, apply=False))

    def test_smoke_server_parses_tools_list(self):
        project = self.tmp / "smoke"
        server = project / "plugins" / "fake" / "server.py"
        server.parent.mkdir(parents=True)
        server.write_text(
            "import json, sys\n"
            "for line in sys.stdin:\n"
            "    req = json.loads(line)\n"
            "    if req.get('method') == 'initialize':\n"
            "        out = {'jsonrpc': '2.0', 'id': req.get('id'), 'result': {}}\n"
            "    elif req.get('method') == 'tools/list':\n"
            "        out = {'jsonrpc': '2.0', 'id': req.get('id'),\n"
            "               'result': {'tools': [{'name': 'fake_tool'}]}}\n"
            "    else:\n"
            "        continue\n"
            "    print(json.dumps(out), flush=True)\n",
            encoding="utf-8")
        self.assertEqual(["fake_tool"],
                         self.installer.smoke_server(project, "fake", sys.executable, timeout=15))

    def test_main_dry_run_writes_nothing_and_apply_preserves_keys(self):
        project = self.tmp / "proj"
        config = self.tmp / "zcode.json"
        args = ["--project", str(project), "--zcode-config", str(config),
                "--no-skills", "--no-project-config"]
        with patch.object(self.installer, "smoke_server", return_value=["x"]):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, self.installer.main(args))
        self.assertFalse(config.exists())

        config.write_text('{"keep": true}\n', encoding="utf-8")
        with patch.object(self.installer, "smoke_server", return_value=["x"]):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, self.installer.main(args + ["--apply"]))
        data = json.loads(config.read_text(encoding="utf-8"))
        self.assertTrue(data["keep"])
        self.assertIn("sc2-vibe", data["mcp"]["servers"])
        self.assertIn("sc2-atmosphere", data["mcp"]["servers"])
        self.assertTrue(any(self.tmp.glob("zcode.json.bak-sc2-*")))

    def test_main_aborts_on_skill_conflict_before_writing_config(self):
        project = self.tmp / "proj"
        for name in ("sc2-vibe-editor", "sc2-atmosphere-editor"):
            self._make_skill(project, name)
        home = self.tmp / "home"
        real = home / ".zcode" / "skills" / "sc2-vibe-editor"
        real.mkdir(parents=True)
        config = self.tmp / "zcode.json"
        with patch.object(self.installer.Path, "home", return_value=home), \
                patch.object(self.installer, "smoke_server", return_value=["x"]):
            with contextlib.redirect_stdout(io.StringIO()):
                code = self.installer.main(["--project", str(project),
                                            "--zcode-config", str(config),
                                            "--no-project-config"])
        self.assertEqual(1, code)
        self.assertFalse(config.exists())


class PromptMapTests(unittest.TestCase):
    def test_tavern_ui_cues(self):
        import prompt_map
        found = prompt_map.match_ui_features(
            "酒馆要三选一升级、选英雄、HUD 和排行榜", "tavern")
        ids = [item["id"] for item in found]
        self.assertIn("upgrade_pool", ids)
        self.assertIn("hero_select", ids)
        self.assertIn("hud_board", ids)
        self.assertIn("tavern_leaderboard", ids)
        leaderboard = [item for item in found if item["id"] == "tavern_leaderboard"][0]
        self.assertTrue(leaderboard["implemented"])

    def test_single_unit_ui_cues(self):
        import prompt_map
        found = prompt_map.match_ui_features(
            "单一兵种 5v5，六选一，占塔，Boss 血条，击杀飘字", "single_unit")
        ids = [item["id"] for item in found]
        self.assertIn("unit_select", ids)
        self.assertIn("watchtower_capture", ids)
        self.assertIn("boss_hud", ids)
        self.assertIn("text_tags", ids)

    def test_coop_topbar_ui_cue(self):
        import prompt_map
        found = prompt_map.match_ui_features(
            "合作任务要一个顶栏放 calldown 技能", "coop_commander")
        ids = [item["id"] for item in found]
        self.assertIn("coop_topbar", ids)
        topbar = [item for item in found if item["id"] == "coop_topbar"][0]
        self.assertTrue(topbar["implemented"])
        self.assertIn("caster", topbar["acceptance"])

    def test_no_ui_cue_is_empty(self):
        import prompt_map
        self.assertEqual([], prompt_map.match_ui_features("机枪，150 秒内，每 4 秒出兵",
                                                          "single_unit"))

    def test_plan_carries_ui_features(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief(
            "做一个星际酒馆，三选一升级，显示 HUD")
        ids = [item["id"] for item in plan["ui_features"]]
        self.assertIn("upgrade_pool", ids)
        self.assertIn("hud_board", ids)

    def test_iterate_merges_new_ui_feature(self):
        import vibe_editor
        plan = vibe_editor.plan_from_brief("做一个星际酒馆，6 回合")
        result = vibe_editor.iterate_plan(plan, "加一个三选一升级池")
        ids = [item["id"] for item in result["plan"]["ui_features"]]
        self.assertIn("upgrade_pool", ids)

    def test_capabilities_map_is_complete(self):
        import vibe_editor
        table = vibe_editor.ui_prompt_map()
        ids = {item["id"] for item in table}
        self.assertIn("hud_board", ids)
        self.assertIn("dialog_buttons", ids)
        self.assertIn("upgrade_pool", ids)
        self.assertIn("boss_hud", ids)
        self.assertIn("banpick", ids)
        self.assertIn("mode_select", ids)
        self.assertIn("artifact_energy", ids)
        self.assertIn("sfx", ids)
        self.assertIn("custom_unit_design", ids)
        for item in table:
            self.assertIn("modes", item)
            self.assertIn("cues", item)
            self.assertIn("implemented", item)


class GalaxyPreflightTests(unittest.TestCase):
    def _fake(self, td, body):
        path = Path(td) / "fake_compiler.py"
        path.write_text(body, encoding="utf-8")
        return [sys.executable, str(path)]

    def test_passed_report(self):
        with tempfile.TemporaryDirectory() as td:
            compiler = self._fake(td, "import json\n"
                                     "print(json.dumps({'ok': True, 'verified': True,"
                                     " 'checker_version': 'fake', 'errors': [],"
                                     " 'warnings': []}))\n")
            result = run_preflight(SOURCE, compiler=compiler, mode="warn", timeout=30)
            self.assertEqual("passed", result["status"])
            self.assertEqual("fake", result["checker_version"])
            self.assertEqual(0, result["error_count"])

    def test_failed_report_keeps_trigger_location(self):
        with tempfile.TemporaryDirectory() as td:
            compiler = self._fake(td, "import json, sys\n"
                                     "print(json.dumps({'ok': False, 'verified': False,"
                                     " 'errors': [{'code': 'e_undefFunction',"
                                     " 'message': 'missing body', 'line': 7,"
                                     " 'trigger_object': 'MyTrigger',"
                                     " 'xml_path': 'Root/Item[1]'}], 'warnings': []}))\n"
                                     "sys.exit(1)\n")
            result = run_preflight(SOURCE, compiler=compiler, mode="warn", timeout=30)
            self.assertEqual("failed", result["status"])
            self.assertEqual(1, result["error_count"])
            self.assertEqual("e_undefFunction", result["errors"][0]["code"])
            self.assertEqual("MyTrigger", result["errors"][0]["trigger_object"])

    def test_mode_validation_and_off(self):
        self.assertEqual("off", normalize_mode(None))
        self.assertEqual("strict", normalize_mode({"mode": "strict"}))
        with self.assertRaises(ValueError):
            normalize_mode("sometimes")
        self.assertEqual({"status": "off", "mode": "off"},
                         run_preflight(SOURCE, mode="off"))


class SemanticDiffTests(unittest.TestCase):
    def test_xml_field_change_is_reported_by_identity_path(self):
        left = (b'<Catalog><CUnit id="Marine"><CostResource index="0" value="100"/>'
                b'</CUnit></Catalog>')
        right = (b'<Catalog><CUnit id="Marine"><CostResource index="0" value="0"/>'
                 b'</CUnit></Catalog>')
        result = diff_xml(left, right)
        self.assertEqual("xml", result["format"])
        self.assertEqual([], result["objects_added"])
        self.assertEqual([], result["objects_removed"])
        self.assertEqual(1, len(result["fields_changed"]))
        self.assertIn("CUnit[id=Marine]", result["fields_changed"][0]["path"])
        self.assertEqual("value", result["fields_changed"][0]["attributes"][0]["attribute"])
        self.assertEqual("100", result["fields_changed"][0]["attributes"][0]["old"])
        self.assertEqual("0", result["fields_changed"][0]["attributes"][0]["new"])

    def test_binary_member_falls_back_to_hashes(self):
        result = diff_member("Minimap.tga", b"left", b"right")
        self.assertEqual("binary", result["format"])
        self.assertNotEqual(result["left_sha256"], result["right_sha256"])


class PackagingTests(unittest.TestCase):
    """插件包内的副本必须与项目真源/版本一致，避免装出去的是旧技能。"""

    def test_plugin_version_matches_server(self):
        root = HERE.parent
        manifest = json.loads((root / "plugins" / "sc2-vibe" / "plugin.json")
                              .read_text(encoding="utf-8"))
        server = (root / "plugins" / "sc2-vibe" / "server.py").read_text(encoding="utf-8")
        self.assertIn('"version": "%s"' % manifest["version"], server)

    def test_plugin_skill_matches_project_skill(self):
        root = HERE.parent
        project = root / ".zcode" / "skills" / "sc2-vibe-editor" / "SKILL.md"
        plugin = root / "plugins" / "sc2-vibe" / "skills" / "sc2-vibe-editor" / "SKILL.md"
        self.assertEqual(project.read_bytes(), plugin.read_bytes())

    def test_plugin_reference_matches_root_reference(self):
        root = HERE.parent
        for name in ("arcade-patterns.md", "arcade-teardown.md", "ui-patterns.md"):
            project = root / "references" / name
            plugin = (root / "plugins" / "sc2-vibe" / "skills" / "sc2-vibe-editor"
                      / "references" / name)
            self.assertEqual(project.read_bytes(), plugin.read_bytes(), name)


if __name__ == "__main__":
    unittest.main()
