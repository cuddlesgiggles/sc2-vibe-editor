#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""SC2 Vibe 一键安装器（默认 dry-run，--apply 才写）。

做的事：
  1. 把 sc2-vibe / sc2-atmosphere 注册到 ZCode 用户级 MCP 配置
     （~/.zcode/cli/config.json；项目级 .zcode/config.json 同步更新）；
  2. 对两个 MCP server 做 stdio 冒烟（initialize + tools/list）；
  3. 把两个技能 junction 到 ~/.zcode/skills（可选 --no-skills）；
  4. 把 references/arcade-patterns.md 同步进插件技能目录，保证技能自包含。

安全：
  - 默认 dry-run，不写任何文件；
  - 写配置前按时间戳备份；
  - 技能目标已存在且不是指向本插件的链时，报 CONFLICT 并停止，不覆盖用户目录。

用法：
  python install.py                 # 预览
  python install.py --apply         # 执行
  python install.py --check         # 只跑 MCP 冒烟
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVER_NAMES = ("sc2-vibe", "sc2-atmosphere")
SKILL_NAMES = ("sc2-vibe-editor", "sc2-atmosphere-editor")
DEFAULT_ZCODE = Path.home() / ".zcode" / "cli" / "config.json"


def _server_path(project: Path, name: str) -> Path:
    return project / "plugins" / name / "server.py"


def _skill_path(project: Path, name: str) -> Path:
    return project / "plugins" / ("sc2-vibe" if name == "sc2-vibe-editor" else "sc2-atmosphere") \
        / "skills" / name


def server_entry(project: Path, name: str, python: str) -> dict:
    project_text = str(project).replace("\\", "/")
    return {
        "type": "stdio",
        "command": python.replace("\\", "/"),
        "args": [str(_server_path(project, name)).replace("\\", "/")],
        "env": {"SC2_PROJECT": project_text, "PYTHONUNBUFFERED": "1"},
        "enabled": True,
    }


def merge_servers(config: dict, entries: dict) -> list[tuple[str, object, object]]:
    """把 entries 合并进 config['mcp']['servers']，返回 (name, old, new) 变更。"""
    mcp = config.setdefault("mcp", {})
    servers = mcp.setdefault("servers", {})
    changes = []
    for name, entry in entries.items():
        if servers.get(name) != entry:
            changes.append((name, servers.get(name), entry))
            servers[name] = entry
    return changes


def load_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict, *, backup: bool = True) -> Path | None:
    """先写临时文件并回读校验，再原子替换；旧文件按时间戳备份。"""
    backup_path = None
    if backup and path.is_file():
        backup_path = path.with_name(path.name + ".bak-sc2-" + time.strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(path, backup_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    tmp = path.with_name(path.name + ".tmp-sc2-" + str(os.getpid()))
    try:
        tmp.write_text(text, encoding="utf-8")
        if json.loads(tmp.read_text(encoding="utf-8")) != data:
            raise RuntimeError("配置回读不一致: %s" % tmp)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    return backup_path


def smoke_server(project: Path, name: str, python: str, timeout: float = 30.0) -> list[str]:
    """按 MCP stdio 协议握手，返回 tools/list 的工具名。"""
    server = _server_path(project, name)
    if not server.is_file():
        raise RuntimeError("server 不存在: %s" % server)
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    env = os.environ.copy()
    env["SC2_PROJECT"] = str(project)
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.Popen(
        [python, str(server)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", env=env,
    )
    payload = "\n".join(json.dumps(item, ensure_ascii=False) for item in requests) + "\n"
    try:
        stdout, stderr = proc.communicate(payload, timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise RuntimeError("%s 冒烟超时（%.0fs）" % (name, timeout))
    tools: list[str] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if message.get("id") == 2:
            tools = [item.get("name") for item in
                     (message.get("result") or {}).get("tools", [])]
    if not tools:
        raise RuntimeError("%s 冒烟失败：没有 tools/list 结果\n%s" % (name, stderr[-800:]))
    return tools


def _is_link(path: Path) -> bool:
    checker = getattr(path, "is_junction", None)
    if checker and checker():
        return True
    return path.is_symlink()


def skill_status(source: Path, target: Path) -> str:
    if not source.is_dir():
        return "missing-source"
    # 断链时 target.exists() 为 False，但路径仍被占用；必须用 lexists。
    if not os.path.lexists(target):
        return "new"
    if _is_link(target):
        try:
            if target.resolve() == source.resolve():
                return "linked"
        except OSError:
            pass
        return "conflict-other-link"
    return "conflict-real-dir"


def install_skill(source: Path, target: Path) -> None:
    if os.path.lexists(target):
        raise RuntimeError("技能目标已存在，拒绝覆盖: %s" % target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(target), str(source)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        if result.returncode != 0:
            raise RuntimeError("创建 junction 失败: %s\n%s" % (target, result.stderr or result.stdout))
    else:
        target.symlink_to(source, target_is_directory=True)
    if not (target / "SKILL.md").is_file():
        raise RuntimeError("junction 已建但读不到 SKILL.md: %s" % target)


def sync_skill_reference(project: Path, *, apply: bool) -> str:
    source = project / "references" / "arcade-patterns.md"
    target = _skill_path(project, "sc2-vibe-editor") / "references" / "arcade-patterns.md"
    if not source.is_file():
        return "missing: %s" % source
    if target.is_file() and target.read_bytes() == source.read_bytes():
        return "up-to-date: %s" % target
    if apply:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return "copied: %s" % target
    return "would copy: %s" % target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="SC2 Vibe 一键安装（默认 dry-run）")
    parser.add_argument("--apply", action="store_true", help="真正写入配置/技能")
    parser.add_argument("--check", action="store_true", help="只做 MCP 冒烟，不写文件")
    parser.add_argument("--project", default=str(ROOT), help="插件项目根（默认本文件所在目录）")
    parser.add_argument("--zcode-config", default=str(DEFAULT_ZCODE), help="ZCode 用户级 MCP 配置")
    parser.add_argument("--python", default=sys.executable, help="运行 server 的 Python")
    parser.add_argument("--no-project-config", action="store_true", help="不更新项目级 .zcode/config.json")
    parser.add_argument("--no-skills", action="store_true", help="不安装技能 junction")
    args = parser.parse_args(argv)

    project = Path(args.project).resolve()
    python = str(Path(args.python).resolve()) if Path(args.python).is_file() else args.python
    entries = {name: server_entry(project, name, python) for name in SERVER_NAMES}

    print("SC2 Vibe installer  %s" % ("APPLY" if args.apply else "DRY-RUN"))
    print("project:", project)
    print("python :", python)

    # 1) 冒烟必须先过，避免把坏 server 写进配置
    smoke_ok = True
    for name in SERVER_NAMES:
        try:
            tools = smoke_server(project, name, python)
            print("smoke  %-16s %2d tools  %s" % (name, len(tools), ", ".join(tools[:4]) + "..."))
        except Exception as exc:
            smoke_ok = False
            print("smoke  %-16s FAIL  %s" % (name, exc))
    if not smoke_ok:
        print("\n冒烟失败，未写任何配置。")
        return 1
    if args.check:
        print("\ncheck 通过。")
        return 0

    # 2) 技能目标冲突先检查，避免写了一半
    skill_sources = {name: _skill_path(project, name) for name in SKILL_NAMES}
    skill_targets = {name: Path.home() / ".zcode" / "skills" / name for name in SKILL_NAMES}
    skill_statuses = {}
    if not args.no_skills:
        for name in SKILL_NAMES:
            status = skill_status(skill_sources[name], skill_targets[name])
            skill_statuses[name] = status
            print("skill  %-24s %s" % (name, status))
        conflicts = [name for name, status in skill_statuses.items()
                     if status.startswith("conflict") or status == "missing-source"]
        if conflicts:
            print("\n技能目标冲突/源缺失，未写任何配置：%s" % ", ".join(conflicts))
            return 1
        reference_status = sync_skill_reference(project, apply=False)
        if reference_status.startswith("missing"):
            print("\n技能引用缺失，未写任何配置：%s" % reference_status)
            return 1
        if not args.apply:
            print("skill  reference:", reference_status)

    # 3) 配置合并
    configs = [Path(args.zcode_config)]
    if not args.no_project_config:
        configs.append(project / ".zcode" / "config.json")
    total_changes = 0
    for config_path in configs:
        config = load_json(config_path)
        changes = merge_servers(config, entries)
        total_changes += len(changes)
        print("config", config_path, "->", "unchanged" if not changes else
              ", ".join("%s %s" % ("add" if old is None else "update", name)
                        for name, old, _ in changes))
        if args.apply and changes:
            backup = write_json(config_path, config)
            if backup:
                print("       backup:", backup)
    if not args.apply:
        print("\n预览完成；加 --apply 执行。")
        return 0

    # 4) 技能 junction + 引用同步
    if not args.no_skills:
        print("skill  reference:", sync_skill_reference(project, apply=True))
        for name in SKILL_NAMES:
            if skill_statuses.get(name) == "linked":
                print("skill  %-24s already linked" % name)
                continue
            install_skill(skill_sources[name], skill_targets[name])
            print("skill  %-24s linked -> %s" % (name, skill_targets[name]))

    print("\n完成。重启 ZCode（或开新会话）后生效；之后可用 sc2_vibe_* / sc2_atmosphere_*。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
