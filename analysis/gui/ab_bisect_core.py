# 对 core_bus.galaxy 做逐块累加的进游戏二分：每步只加一个完整顶层块
import os, re, subprocess, sys

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
A = os.path.join(PROJ, ".workbuddy-ai", "skills", "sc2-autobattler", "assets", "galaxy")
OUT = os.path.join(PROJ, "build", "ab")

ENTRY = '''
void InitGlobals ()
{
}

void InitLibs ()
{
    libNtve_InitLib();
}

void InitTriggers ()
{
}

void InitMap ()
{
    InitLibs();
    InitGlobals();
    InitTriggers();
}
'''

INC = 'include "TriggerLibs/NativeLib"\n'


def split_blocks(text):
    """按顶层块切分：const 行、struct {...}、函数 {...}、全局声明行"""
    lines = text.split("\n")
    blocks, cur, i = [], [], 0
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()
        if not s or s.startswith("//"):
            i += 1
            continue
        if s.startswith("struct ") or s.startswith("void ") or s.startswith("int ") and "(" in s:
            # 收集到配对的右花括号
            buf, depth = [], 0
            while i < len(lines):
                buf.append(lines[i])
                depth += lines[i].count("{") - lines[i].count("}")
                i += 1
                if depth <= 0 and "}" in "".join(buf):
                    break
            blocks.append("\n".join(buf))
            continue
        # 单行声明（const int / 全局变量）
        blocks.append(ln)
        i += 1
    return blocks


def group(blocks):
    """归成 6 个语义组，便于按组累加"""
    consts, struct_, globals_, reg, fire, wrappers = [], [], [], [], [], []
    for b in blocks:
        s = b.strip()
        if s.startswith("const int AB_HOOK"):
            consts.append(b)
        elif s.startswith("struct "):
            struct_.append(b)
        elif s.startswith("void abRegisterHook"):
            reg.append(b)
        elif s.startswith("void abFire"):
            fire.append(b)
        elif s.startswith("void TriggerAddEvent"):
            wrappers.append(b)
        else:
            globals_.append(b)
    return [("B1_consts", consts), ("B2_struct", struct_),
            ("B3_globals", globals_), ("B4_register", reg),
            ("B5_fire", fire), ("B6_wrappers", wrappers)]


def probe(text, tag):
    gx = os.path.join(OUT, "%s.galaxy" % tag)
    open(gx, "w", encoding="utf-8", newline="\n").write(text)
    r = subprocess.run([sys.executable, "-m", "analysis.gui.ab_probe", "one", gx, "32"],
                       cwd=PROJ, capture_output=True, text=True)
    out = (r.stdout or "") + (r.stderr or "")
    verdict = "已进图" if "-> 已进图" in out else "无法打开地图"
    print("%-16s %6dB -> %s" % (tag, len(text.encode()), verdict))
    return verdict


def main():
    core = open(os.path.join(A, "core_bus.galaxy"), encoding="utf-8").read()
    groups = group(split_blocks(core))
    for name, items in groups:
        print("  %-14s %d 块" % (name, len(items)))

    acc = ""
    for idx, (name, items) in enumerate(groups):
        acc = acc + "\n" + "\n".join(items) + "\n"
        tag = "s%d_%s" % (idx + 1, name)
        v = probe(INC + acc + ENTRY, tag)
        if v == "无法打开地图":
            print("\n>>> 断在 %s —— 上一组是好的，问题在这一组里" % name)
            print(">>> 该组内容:")
            for it in items[:4]:
                print("    " + it.strip().split("\n")[0][:90])
            return 0
    print("\n全部累加通过？与 b1_bus 结果矛盾，需复查")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
