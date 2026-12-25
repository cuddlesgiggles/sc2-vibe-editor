# 对 t3 的 24 行 const 做二分（保持脚本语法合法，只增删 const 行）
import os, sys

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
sys.path.insert(0, PROJ)
OUT = os.path.join(PROJ, "build", "ab")
from analysis.gui import ab_probe as P  # noqa: E402


def lines(tag):
    t = open(os.path.join(OUT, tag + ".galaxy"), encoding="utf-8").read()
    return t.split("\n")


def consts(tag):
    return [ln for ln in lines(tag) if ln.strip().startswith("const int")]


def rest(tag):
    return [ln for ln in lines(tag) if not ln.strip().startswith("const int")]


def build(skel_tag, subset, name):
    r = rest(skel_tag)
    text = "\n".join(r[:2] + subset + r[2:])
    p = os.path.join(OUT, "%s.galaxy" % name)
    open(p, "w", encoding="utf-8", newline="\n").write(text)
    return p


def fails(subset, name):
    p = build("t3_s1_ascii", subset, name)
    v = P.probe(p, name, wait=16.0, tries=1)
    return v == "无法打开地图"


def main():
    allc = consts("t3_s1_ascii")
    print("const 行数:", len(allc))
    assert fails(allc, "bz_full"), "全集未复现失败"
    cur, n = list(allc), 2
    step = 0
    while len(cur) > 1:
        chunk = max(1, len(cur) // n)
        reduced = False
        for i in range(0, len(cur), chunk):
            cand = cur[:i] + cur[i + chunk:]
            if not cand:
                continue
            step += 1
            if fails(cand, "bz_%02d" % step):
                print("  第%d步: 去掉 [%d:%d] 仍失败 -> 剩 %d 行" % (step, i, i + chunk, len(cand)))
                cur = cand
                n = max(2, n - 1)
                reduced = True
                break
        if not reduced:
            if n >= len(cur):
                break
            n = min(len(cur), n * 2)
    print("\n最小失败集合（%d 行）:" % len(cur))
    for ln in cur:
        print("   " + repr(ln))
    # 再确认：只留这 1 行是否真失败
    fails(cur, "bz_final")


if __name__ == "__main__":
    main()
