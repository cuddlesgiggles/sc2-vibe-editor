# -*- coding: utf-8 -*-
"""Galaxy 静态编译预检（可选）。

调用外部 GalaxyScriptCompiler（https://github.com/NstzJC/GalaxyScriptCompiler）
对地图做 `--offline --verify-compile --json`。它不启动编辑器/游戏，只回答
"Galaxy/触发器能否通过编译"；我们仍以两轮进图 + Bank 作为最终验收。

设计约束：
  * 默认 off，不改变现有流水线；
  * 编译器路径必须显式给（env SC2_GALAXY_COMPILER 或 plan.galaxy_preflight.compiler）；
  * 在临时目录里的地图副本上运行，避免工具写回源图；
  * 不随我们分发 GalaxyScriptCompiler，也不复制它随附的暴雪库。
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

ENV_COMPILER = "SC2_GALAXY_COMPILER"
VALID_MODES = ("off", "warn", "strict")


class GalaxyPreflightError(RuntimeError):
    pass


def normalize_mode(value: Any) -> str:
    if value is None:
        return "off"
    if isinstance(value, dict):
        value = value.get("mode", "warn")
    text = str(value).strip().lower()
    if text not in VALID_MODES:
        raise ValueError("galaxy_preflight.mode 只支持 %s" % (VALID_MODES,))
    return text


def _split_command(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        parts = [str(item) for item in value if str(item)]
        parts = [str(Path(item).resolve()) if not item.startswith("-")
                 and Path(item).is_file() else item for item in parts]
        return parts or None
    text = str(value).strip()
    if not text:
        return None
    if text.startswith("["):
        parsed = json.loads(text)
        if not isinstance(parsed, list) or not parsed:
            raise ValueError("galaxy compiler 命令 JSON 必须是非空数组")
        parts = [str(item) for item in parsed]
        parts = [str(Path(item).resolve()) if not item.startswith("-")
                 and Path(item).is_file() else item for item in parts]
        return parts or None
    if Path(text).is_file():
        return [str(Path(text).resolve())]
    parts = shlex.split(text, posix=True)
    parts = [str(Path(item).resolve()) if not item.startswith("-")
             and Path(item).is_file() else item for item in parts]
    return parts or None


def resolve_compiler(compiler: Any = None) -> list[str] | None:
    """返回可执行命令前缀；找不到返回 None。"""
    command = _split_command(compiler)
    if command is None:
        command = _split_command(os.environ.get(ENV_COMPILER))
    if command is None:
        for name in ("GalaxyScriptCompiler", "galaxy-script-compiler"):
            found = shutil.which(name)
            if found:
                command = [found]
                break
    return command


def _extract_json(text: str) -> dict | None:
    """GalaxyScriptCompiler --json 可能前面有日志；从第一个 '{' 起尝试解析。"""
    if not text:
        return None
    start = text.find("{")
    while start >= 0:
        try:
            value = json.loads(text[start:])
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
        start = text.find("{", start + 1)
    return None


def _short_diagnostics(items: Any, limit: int = 20) -> list[dict]:
    out = []
    if not isinstance(items, list):
        return out
    for item in items[:limit]:
        if not isinstance(item, dict):
            out.append({"message": str(item)[:300]})
            continue
        row = {}
        for key in ("code", "message", "severity", "file", "line", "column",
                    "trigger_object", "xml_path"):
            if item.get(key) not in (None, ""):
                row[key] = item[key]
        out.append(row)
    return out


def run_preflight(map_path: str | os.PathLike[str], *,
                  compiler: Any = None, mode: str = "warn",
                  timeout: float = 180.0,
                  extra_args: list[str] | None = None) -> dict:
    """对地图副本跑一次 Galaxy 编译预检。

    status: off / unavailable / passed / failed / error
    """
    mode = normalize_mode(mode)
    if mode == "off":
        return {"status": "off", "mode": mode}
    command = resolve_compiler(compiler)
    if command is None:
        return {
            "status": "unavailable",
            "mode": mode,
            "reason": "未找到 GalaxyScriptCompiler；设置 %s 或 plan.galaxy_preflight.compiler"
                      % ENV_COMPILER,
        }
    source = Path(map_path).resolve()
    if not source.is_file():
        raise FileNotFoundError("地图不存在: %s" % source)
    args = [str(source), "--offline", "--verify-compile", "--json"]
    if extra_args:
        args.extend(str(item) for item in extra_args)
    if mode == "strict":
        args.append("--require-verified")
    with tempfile.TemporaryDirectory(prefix="sc2-galaxy-preflight-") as td:
        copy = Path(td) / source.name
        shutil.copy2(source, copy)
        try:
            proc = subprocess.run(
                command + [str(copy)] + args[1:],
                cwd=td, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=timeout,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
        except subprocess.TimeoutExpired:
            return {"status": "error", "mode": mode, "reason": "timeout",
                    "timeout": timeout, "compiler": command}
        except OSError as exc:
            return {"status": "error", "mode": mode,
                    "reason": "无法启动编译器: %s" % exc, "compiler": command}
        report = _extract_json(proc.stdout) or _extract_json(proc.stderr) or {}
        ok = report.get("ok")
        verified = report.get("verified")
        errors = report.get("errors")
        warnings = report.get("warnings")
        if errors is None and isinstance(report.get("diagnostics"), dict):
            errors = report["diagnostics"].get("errors")
            warnings = warnings or report["diagnostics"].get("warnings")
        if proc.returncode == 0 and ok is not False and verified is not False:
            status = "passed"
        elif proc.returncode in (0, 1):
            status = "failed"
        else:
            status = "error"
        result = {
            "status": status,
            "mode": mode,
            "returncode": proc.returncode,
            "compiler": command,
            "checker_version": report.get("checker_version")
            or report.get("version"),
            "ok": ok,
            "verified": verified,
            "report_status": report.get("status"),
            "error_count": len(errors) if isinstance(errors, list) else report.get("error_count"),
            "warning_count": len(warnings) if isinstance(warnings, list)
            else report.get("warning_count"),
            "errors": _short_diagnostics(errors),
            "warnings": _short_diagnostics(warnings, 10),
        }
        if status != "passed":
            tail = (proc.stderr or proc.stdout or "").strip()[-800:]
            if tail:
                result["output_tail"] = tail
        return result
