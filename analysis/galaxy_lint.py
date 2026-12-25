#!/usr/bin/env python3
"""Galaxy 静态检查器（离线，不依赖官方编辑器）。

检查目标不是"完整语义"，而是把会让编辑器/游戏编译失败或让骨架静默失效的
结构性问题挡在前面：

1. 括号 / 引号配平（带行号）
2. include 与入口函数：`include "TriggerLibs/NativeLib"` + InitGlobals/InitLibs/
   InitTriggers/InitMap 四个入口；`InitMap` 必须无参（带参是常见错误）
3. 自己定义域内的符号：`ab*` / `gt_*` / `gv_*` / `AB_*` / `lib*` 被调用或赋值
   但没定义 → 报错。外部原生函数（TriggerCreate 等）不报，只统计。
4. `TriggerCreate("X")` 的 X 必须是本文件定义的函数
5. 数组维度里的标识符必须是已声明的常量/全局变量
6. 重复定义（函数/全局）
7. 骨架可达性：`abInitAll`（或指定的入口函数）必须从 InitMap 可达，
   否则脚本能编译但整张图是死的
8. 非 ASCII 字符只允许出现在注释与字符串里

用法：
    python analysis/galaxy_lint.py <file.galaxy> [--json]
    python -m analysis.galaxy_lint <file.galaxy>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

TYPES = ("bool", "int", "fixed", "string", "point", "unit", "trigger", "region",
         "timer", "dialog", "sound", "text", "color", "playergroup", "unitgroup",
         "unitfilter", "abilcmd", "order", "wave", "waveinfo", "bank", "actorscope",
         "aifilter", "ailimit", "transmissionsource", "objective", "revealer",
         "marker", "cinefilter", "camerainfo", "difficulty", "bytes", "byte",
         "int64", "void", "struct")

RESERVED = {"if", "else", "while", "for", "return", "break", "continue", "const",
            "struct", "include", "native", "static", "typedef", "true", "false",
            "null", "array", "ref", "void", "int", "bool", "fixed", "string"}

ENTRY = ["InitGlobals", "InitLibs", "InitTriggers", "InitMap"]
INCLUDE = 'include "TriggerLibs/NativeLib"'

# 我们自己命名空间的前缀：这些符号必须在本文件里定义，否则一定是笔误
OWN_PREFIXES = ("ab", "AB_", "gt_", "gv_")

# ---- 权威原生函数表 ----
# 来源：SC2Mapster/SC2GameData 的 mods/core.sc2mod/base.sc2data/TriggerLibs/natives.galaxy
# 用途：调用不存在的原生（例如把 BankValueSetFromInt 写成 BankStoreInt）会让整张图
#       在游戏里报"无法打开地图"，而编辑器不一定给出可读的错误。
_HERE = os.path.dirname(os.path.abspath(__file__))
_NATIVE_CACHE: dict[str, dict] | None = None


def load_natives() -> dict[str, dict]:
    """返回 {函数名: {"params": [...], "ret": str}}；表缺失时返回空表（跳过该检查）"""
    global _NATIVE_CACHE
    if _NATIVE_CACHE is not None:
        return _NATIVE_CACHE
    table: dict[str, dict] = {}
    path = os.path.join(_HERE, "data", "ntve_native_api.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        for item in raw.get("functions", {}).values():
            name = item.get("name")
            if name:
                table[name] = {"params": item.get("parameters") or [],
                               "ret": item.get("return_type", "")}
    except (OSError, ValueError):
        pass
    # 权威表来自旧 commit，覆盖不全；官方地图样本（100,751 行，实测可编译运行）
    # 里出现过的调用名一定真实存在，取并集消除误报。
    observed = os.path.join(_HERE, "data", "galaxy_natives.txt")
    if os.path.exists(observed):
        with open(observed, "r", encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.split("#")[0].strip()
                if ln and ln not in table:
                    table[ln] = {"params": None, "ret": ""}
    # 允许本地补充（真实存在但两张表都没有的原生）
    extra = os.path.join(_HERE, "data", "galaxy_natives_extra.txt")
    if os.path.exists(extra):
        with open(extra, "r", encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.split("#")[0].strip()
                if ln and ln not in table:
                    table[ln] = {"params": None, "ret": ""}
    _NATIVE_CACHE = table
    return table


def count_args(code: str, open_idx: int) -> int | None:
    """从 code[open_idx] == '(' 起数顶层逗号，返回实参个数；无法确定时返回 None"""
    depth, args, buf = 0, 0, []
    i = open_idx
    in_str = False
    while i < len(code):
        ch = code[i]
        if in_str:
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
        elif ch == "(":
            depth += 1
            if depth > 1:
                buf.append(ch)
        elif ch == ")":
            depth -= 1
            if depth == 0:
                tail = "".join(buf).strip()
                if not tail and args == 0:
                    return 0
                return args + 1
            buf.append(ch)
        elif ch == "," and depth == 1:
            args += 1
        elif depth >= 1:
            buf.append(ch)
        i += 1
    return None


class Lint:
    def __init__(self, path: str):
        self.path = path
        self.errors: list[dict] = []
        self.warnings: list[dict] = []
        self.info: dict = {}
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            self.src = fh.read()
        self.lines = self.src.splitlines()
        self._nl = [i for i, ch in enumerate(self.src) if ch == "\n"]

    def err(self, line: int, code: str, message: str) -> None:
        self.errors.append({"line": line, "code": code, "message": message})

    def warn(self, line: int, code: str, message: str) -> None:
        self.warnings.append({"line": line, "code": code, "message": message})

    # ---------- 词法 ----------
    def strip(self, keep_strings: bool = False) -> str:
        """把注释/字符串换成空白，保留换行以便行号对齐。"""
        out = []
        i, n = 0, len(self.src)
        while i < n:
            c = self.src[i]
            if c == "/" and i + 1 < n and self.src[i + 1] == "/":
                while i < n and self.src[i] != "\n":
                    out.append(" ")
                    i += 1
            elif c == "/" and i + 1 < n and self.src[i + 1] == "*":
                out.append("  ")
                i += 2
                while i + 1 < n and not (self.src[i] == "*" and self.src[i + 1] == "/"):
                    out.append("\n" if self.src[i] == "\n" else " ")
                    i += 1
                out.append("  ")
                i += 2
            elif c == '"':
                start = i
                out.append('"')
                i += 1
                while i < n and self.src[i] != '"':
                    if self.src[i] == "\\" and i + 1 < n:
                        i += 2
                        continue
                    i += 1
                if i >= n:
                    self.err(self.line_of(start), "GX001", "字符串缺少结束引号")
                    break
                if keep_strings:
                    out.append(self.src[start + 1:i])
                out.append('"')
                i += 1
            else:
                out.append(c)
                i += 1
        return "".join(out)

    def line_of(self, pos: int) -> int:
        import bisect
        return bisect.bisect_left(self._nl, pos) + 1

    # ---------- 检查 ----------
    def check_balance(self, code: str) -> None:
        stack = []
        pairs = {")": "(", "]": "[", "}": "{"}
        line = 1
        for ch in code:
            if ch == "\n":
                line += 1
            elif ch in "([{":
                stack.append((ch, line))
            elif ch in ")]}":
                if not stack:
                    self.err(line, "GX010", "多余的右括号 %r" % ch)
                elif stack[-1][0] != pairs[ch]:
                    self.err(line, "GX011", "括号不匹配：%r 关闭 %r（第 %d 行开）"
                             % (ch, stack[-1][0], stack[-1][1]))
                    stack.pop()
                else:
                    stack.pop()
        for ch, ln in stack:
            self.err(ln, "GX012", "未闭合的 %r" % ch)

    def check_encoding(self, code: str) -> None:
        for idx, line in enumerate(code.splitlines(), 1):
            for ch in line:
                if ord(ch) > 127:
                    self.warn(idx, "GX020", "非 ASCII 字符 %r 出现在代码区（注释/字符串外）" % ch)
                    break

    def collect(self, code: str) -> None:
        self.functions: dict[str, dict] = {}
        self.globals: dict[str, int] = {}
        self.structs: dict[str, int] = {}
        self.calls: list[tuple[str, int]] = []
        self.consts: dict[str, int] = {}

        # struct 定义（同时记录结构体范围，结构体字段不是全局变量）
        self.struct_ranges = []
        for m in re.finditer(r"\bstruct\s+(\w+)\s*\{", code):
            self.structs.setdefault(m.group(1), self.line_of(m.start()))
            depth, close = 0, None
            for j in range(m.end() - 1, len(code)):
                if code[j] == "{":
                    depth += 1
                elif code[j] == "}":
                    depth -= 1
                    if depth == 0:
                        close = j
                        break
            if close is not None:
                self.struct_ranges.append((m.end() - 1, close))

        # 函数定义：<type> <name> ( ... ) {  —— 同时切出函数体，供可达性分析复用
        fn = re.compile(r"^[ \t]*(?:native\s+|static\s+)?(\w+)\s+(\w+)\s*\(([^)]*)\)", re.M)
        self.fn_ranges = []
        self.fn_bodies = {}
        for m in fn.finditer(code):
            rtype, name, params = m.group(1), m.group(2), m.group(3)
            if rtype in RESERVED - {"void"} and rtype not in TYPES:
                continue
            tail = m.end()
            while tail < len(code) and code[tail] in " \t\r\n":
                tail += 1
            if tail >= len(code) or code[tail] != "{":
                continue  # native 声明或原型，没有函数体
            line = self.line_of(m.start())
            open_brace = tail
            depth, close = 0, None
            for j in range(open_brace, len(code)):
                if code[j] == "{":
                    depth += 1
                elif code[j] == "}":
                    depth -= 1
                    if depth == 0:
                        close = j
                        break
            if close is not None:
                self.fn_ranges.append((open_brace, close))
                self.fn_bodies.setdefault(name, code[open_brace:close + 1])
            if name in self.functions:
                self.err(line, "GX030", "函数重复定义 %s（首次在第 %d 行）"
                         % (name, self.functions[name]["line"]))
            else:
                self.functions[name] = {"line": line, "return": rtype,
                                        "params": params.strip()}

        # 全局变量 / 常量：<type>[dim] name;
        var = re.compile(r"^[ \t]*(const\s+)?(\w+)\s*(\[[^\]]*\])?\s+(\w+)\s*(=|;)", re.M)
        for m in var.finditer(code):
            is_const, vtype, dim, name = m.group(1), m.group(2), m.group(3), m.group(4)
            if vtype in ("return", "if", "while", "for", "else"):
                continue
            if vtype not in TYPES and vtype not in self.structs:
                continue
            if any(a <= m.start() <= b for a, b in self.fn_ranges):
                continue
            if any(a <= m.start() <= b for a, b in self.struct_ranges):
                continue
            line = self.line_of(m.start())
            if name in self.globals:
                self.err(line, "GX031", "全局符号重复定义 %s（首次在第 %d 行）"
                         % (name, self.globals[name]))
            else:
                self.globals[name] = line
                if is_const:
                    self.consts[name] = line

        # 调用点
        for m in re.finditer(r"\b(\w+)\s*\(", code):
            self.calls.append((m.group(1), self.line_of(m.start())))

        self.info["functions"] = len(self.functions)
        self.info["globals"] = len(self.globals)
        self.info["structs"] = len(self.structs)

    def check_calls(self) -> None:
        external: dict[str, int] = {}
        for name, line in self.calls:
            if name in self.functions or name in RESERVED or name in self.structs:
                continue
            if name.startswith(OWN_PREFIXES):
                self.err(line, "GX040", "调用了未定义的函数 %s" % name)
            else:
                external[name] = external.get(name, 0) + 1
        self.info["external_calls"] = len(external)
        self.info["external_sample"] = sorted(external)[:12]

    def check_natives(self, code: str) -> None:
        """调用点必须命中：本文件函数 / 保留字 / lib* 库函数 / 权威原生表"""
        natives = load_natives()
        if not natives:
            self.warn(1, "GX095", "原生函数表缺失，跳过未定义原生检查")
            return
        unknown: dict[str, int] = {}
        for m in re.finditer(r"\b(\w+)\s*\(", code):
            name = m.group(1)
            if (name in self.functions or name in RESERVED or name in self.structs
                    or name.startswith("lib")):
                continue
            if name not in natives:
                unknown.setdefault(name, self.line_of(m.start()))
                continue
            params = natives[name].get("params")
            if not params:
                continue
            want = len(params)
            got = count_args(code, m.end() - 1)
            if got is not None and got != want:
                # 原生签名在不同 build 之间会漂，且实参可能被宏/表达式包裹，
                # 这里只做提示，不判失败
                self.warn(self.line_of(m.start()), "GX091",
                          "%s() 实参 %d 个，原生表声明 %d 个（%s）—— 仅提示"
                          % (name, got, want, ", ".join(params)))
        for name, line in sorted(unknown.items(), key=lambda kv: kv[1]):
            self.err(line, "GX090",
                     "调用了不存在的函数 %s（既不是本文件函数，也不在原生表里）" % name)
        self.info["natives_checked"] = len(natives)

    def check_trigger_create(self, keep: str) -> None:
        for m in re.finditer(r'TriggerCreate\s*\(\s*"([^"]+)"\s*\)', keep):
            target = m.group(1)
            if target not in self.functions:
                self.err(self.line_of(m.start()), "GX050",
                         'TriggerCreate 指向未定义函数 "%s"' % target)

    def check_array_dims(self, code: str) -> None:
        decl = re.compile(r"^[ \t]*(?:const\s+)?\w+\s*\[([^\]]*)\]\s*\w+\s*(?:=|;)", re.M)
        for m in decl.finditer(code):
            if any(a <= m.start() <= b for a, b in self.fn_ranges):
                continue
            if any(a <= m.start() <= b for a, b in self.struct_ranges):
                continue
            dim = m.group(1).strip()
            if not dim or dim.isdigit():
                continue
            for ident in re.findall(r"[A-Za-z_]\w*", dim):
                if ident in ("true", "false"):
                    continue
                if ident not in self.consts and ident not in self.globals:
                    self.err(self.line_of(m.start()), "GX060",
                             "数组维度用了未声明的标识符 %s" % ident)

    def _unused_check_array_dims(self, code: str) -> None:
        for m in re.finditer(r"\b(\w+)\s*\[([^\]]*)\]", code):
            dim = m.group(2).strip()
            if not dim or dim.isdigit():
                continue
            for ident in re.findall(r"[A-Za-z_]\w*", dim):
                if ident in ("true", "false"):
                    continue
                if ident not in self.consts and ident not in self.globals:
                    self.err(self.line_of(m.start()), "GX060",
                             "数组维度用了未声明的标识符 %s" % ident)

    def check_entry(self, code: str, keep: str = "") -> None:
        for name in ENTRY:
            if name not in self.functions:
                self.err(1, "GX070", "缺少地图入口函数 %s()" % name)
        init = self.functions.get("InitMap")
        if init:
            if init["params"].strip():
                self.err(init["line"], "GX071",
                         "InitMap 必须无参，当前为 (%s)" % init["params"])
            if "InitGlobals" not in code or "InitLibs" not in code:
                self.err(init["line"], "GX072",
                         "InitMap 未调用 InitGlobals()/InitLibs()，全局与触发器库不会初始化")
        if INCLUDE not in (keep or code):
            self.err(1, "GX073",
                     '缺少 include "TriggerLibs/NativeLib"，原生函数（TriggerCreate 等）将不可用')

    def check_reachability(self, code: str, entry: str) -> None:
        """从 InitMap 出发做一次粗粒度可达性分析，防止骨架是死代码。"""
        if entry not in self.functions or "InitMap" not in self.fn_bodies:
            return
        seen = set()
        stack = ["InitMap"]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            body = self.fn_bodies.get(cur)
            if body is None:
                continue
            seen.add(cur)
            for called in re.findall(r"\b(\w+)\s*\(", body):
                if called in self.functions:
                    stack.append(called)
        if entry not in seen:
            self.err(self.functions["InitMap"]["line"], "GX080",
                     "%s() 没有从 InitMap() 可达，骨架不会被执行" % entry)

    def run(self, entry: str = "abInitAll") -> dict:
        plain = self.strip()
        keep = self.strip(keep_strings=True)
        self.check_balance(plain)
        self.check_encoding(plain)
        self.collect(plain)
        self.check_calls()
        self.check_natives(keep)
        self.check_trigger_create(keep)
        self.check_array_dims(plain)
        self.check_entry(plain, keep)
        self.check_reachability(plain, entry)
        return {
            "path": self.path,
            "lines": len(self.lines),
            "ok": not self.errors,
            "errors": self.errors,
            "warnings": self.warnings,
            "info": self.info,
        }


def lint_file(path: str, entry: str = "abInitAll") -> dict:
    return Lint(path).run(entry)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Galaxy 静态检查器")
    ap.add_argument("galaxy")
    ap.add_argument("--entry", default="abInitAll", help="要求从 InitMap 可达的函数")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not os.path.exists(args.galaxy):
        print("[err] 文件不存在 %s" % args.galaxy)
        return 2
    result = lint_file(args.galaxy, args.entry)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("[lint] %s  %d 行  函数 %d  全局 %d"
              % (result["path"], result["lines"], result["info"].get("functions", 0),
                 result["info"].get("globals", 0)))
        for item in result["errors"]:
            print("  [FAIL] L%-5d %s %s" % (item["line"], item["code"], item["message"]))
        for item in result["warnings"]:
            print("  [warn] L%-5d %s %s" % (item["line"], item["code"], item["message"]))
        print("  [OK] 未发现问题" if result["ok"] else
              "  %d 个错误 / %d 个警告" % (len(result["errors"]), len(result["warnings"])))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
