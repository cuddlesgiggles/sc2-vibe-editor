# 拼平骨架按模块累加，用游戏做判据做二分
import os, sys

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
sys.path.insert(0, PROJ)
A = os.path.join(PROJ, ".workbuddy-ai", "skills", "sc2-autobattler", "assets", "galaxy")
OUT = os.path.join(PROJ, "build", "ab")
from analysis.gui import ab_probe as P  # noqa: E402

INC = 'include "TriggerLibs/NativeLib"'


def clean(path):
    out = []
    for ln in open(path, encoding="utf-8").read().split("\n"):
        s = ln.split("//")[0].rstrip()
        if s.strip():
            out.append(s)
    return out


def entry_body(initmap_calls, inittrig_calls):
    return [
        "void InitGlobals ()", "{", "}",
        "void InitLibs ()", "{", "    libNtve_InitLib();", "}",
        "void InitTriggers ()", "{",
    ] + ["    " + c for c in inittrig_calls] + [
        "}",
        "void InitMap ()", "{",
        "    InitLibs();", "    InitGlobals();", "    InitTriggers();",
    ] + ["    " + c for c in initmap_calls] + ["}"]


CASES = [
    ("k1_core", ["core_bus.galaxy"], [], []),
    ("k2_round", ["core_bus.galaxy", "round_loop.galaxy"], [], ["abInitRoundTimer();"]),
    ("k3_shop", ["core_bus.galaxy", "round_loop.galaxy", "shop.galaxy"], [],
     ["abInitShop();", "abInitRoundTimer();"]),
    ("k4_cards", ["core_bus.galaxy", "round_loop.galaxy", "shop.galaxy", "sample_card.galaxy"],
     ["abInitCards();"], ["abInitAll();"]),
]


def build(mods, trig, mcall):
    parts = [INC]
    for m in mods:
        parts += clean(os.path.join(A, m))
    parts += entry_body(mcall, trig)
    text = "".join(c if ord(c) < 128 else " " for c in "\n".join(parts) + "\n")
    return text


def main():
    for tag, mods, trig, mcall in CASES:
        text = build(mods, trig, mcall)
        p = os.path.join(OUT, "%s.galaxy" % tag)
        open(p, "w", encoding="utf-8", newline="\n").write(text)
        v = P.probe(p, tag, wait=16.0, tries=1)
        print(">>> %-10s %6dB  %s" % (tag, len(text.encode()), v), flush=True)
        if v == "无法打开地图":
            print("    断在 %s —— 该模块有问题" % (mods[-1]), flush=True)
            return 0
    print("全部通过", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
