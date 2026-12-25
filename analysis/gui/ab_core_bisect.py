# core_bus 内部逐组累加，用游戏判定
import os, sys

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
sys.path.insert(0, PROJ)
A = os.path.join(PROJ, ".workbuddy-ai", "skills", "sc2-autobattler", "assets", "galaxy")
OUT = os.path.join(PROJ, "build", "ab")
from analysis.gui import ab_probe as P  # noqa: E402

INC = 'include "TriggerLibs/NativeLib"'
ENTRY = ["void InitGlobals ()", "{", "}",
         "void InitLibs ()", "{", "    libNtve_InitLib();", "}",
         "void InitTriggers ()", "{", "}",
         "void InitMap ()", "{", "    InitLibs();", "    InitGlobals();", "    InitTriggers();", "}"]


def clean_lines(path):
    out = []
    for ln in open(path, encoding="utf-8").read().split("\n"):
        s = ln.split("//")[0].rstrip()
        if s.strip():
            out.append(s)
    return out


def groups():
    lines = clean_lines(os.path.join(A, "core_bus.galaxy"))
    consts, struct_, glob, reg, fire, wrap = [], [], [], [], [], []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("struct ") or s.startswith("void "):
            buf, depth = [], 0
            while i < len(lines):
                buf.append(lines[i])
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
                if depth <= 0 and "}" in "".join(buf):
                    break
            body = "\n".join(buf)
            if s.startswith("struct "):
                struct_.append(body)
            elif "abRegisterHook" in s:
                reg.append(body)
            elif "abFire" in s:
                fire.append(body)
            else:
                wrap.append(body)
            continue
        if s.startswith("const int AB_HOOK"):
            consts.append(lines[i])
        else:
            glob.append(lines[i])
        i += 1
    return [("consts", consts), ("struct", struct_), ("globals", glob),
            ("register", reg), ("fire", fire), ("wrappers", wrap)]


def run_case(tag, blocks):
    text = "\n".join([INC] + blocks + ENTRY) + "\n"
    p = os.path.join(OUT, "%s.galaxy" % tag)
    open(p, "w", encoding="utf-8", newline="\n").write(text)
    return P.probe(p, tag, wait=16.0, tries=1)


def main():
    gs = groups()
    for name, items in gs:
        print("  %-10s %d 块" % (name, len(items)), flush=True)
    acc = []
    for idx, (name, items) in enumerate(gs):
        acc = acc + items
        tag = "c%d_%s" % (idx + 1, name)
        v = run_case(tag, acc)
        print(">>> %-14s %s" % (tag, v), flush=True)
        if v == "无法打开地图":
            print("    断在 %s" % name, flush=True)
            print("    内容:")
            for it in items:
                for ln in it.split("\n")[:6]:
                    print("      " + ln, flush=True)
            return 0
    print("全部通过（与 k1_core 矛盾）", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
