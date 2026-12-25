# 对 t3_s1_ascii 的 24 行 const 做 delta-debug，找最小失败集合
import os, sys

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
sys.path.insert(0, PROJ)
OUT = os.path.join(PROJ, "build", "ab")

from analysis.gui import ab_probe as P  # noqa: E402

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


def lines_of_t3():
    src = open(os.path.join(OUT, "t3_s1_ascii.galaxy"), encoding="utf-8").read()
    return [ln for ln in src.split("\n") if ln.strip().startswith("const int")]


def test(subset, tag):
    text = INC + "\n".join(subset) + "\n" + ENTRY
    gx = os.path.join(OUT, "%s.galaxy" % tag)
    open(gx, "w", encoding="utf-8", newline="\n").write(text)
    v = P.probe(gx, tag, wait=20.0, tries=1)
    return v == "无法打开地图"


def ddmin(items, tag_prefix):
    """返回一个最小的失败子集（失败=无法打开地图）"""
    assert test(items, tag_prefix + "_full"), "全集竟然通过了，前提不成立"
    cur = list(items)
    n = 2
    while len(cur) >= 1:
        chunk = max(1, len(cur) // n)
        reduced = False
        for i in range(0, len(cur), chunk):
            cand = cur[:i] + cur[i + chunk:]
            if not cand:
                continue
            if test(cand, "%s_r%d_%d" % (tag_prefix, n, i)):
                cur = cand
                n = max(2, n - 1)
                reduced = True
                print("  缩小到 %d 行" % len(cur))
                break
        if not reduced:
            if n >= len(cur):
                break
            n = min(len(cur), n * 2)
    return cur


if __name__ == "__main__":
    items = lines_of_t3()
    print("t3 const 行数:", len(items))
    minimal = ddmin(items, "dd")
    print("\n最小失败集合（%d 行）:" % len(minimal))
    for ln in minimal:
        print("   " + ln.strip())
