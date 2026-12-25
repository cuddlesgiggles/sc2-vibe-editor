# 按模块组合生成候选脚本并注入地图，用于「游戏能否打开」二分
import os, subprocess, sys

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
A = os.path.join(PROJ, ".workbuddy-ai", "skills", "sc2-autobattler", "assets", "galaxy")
OUT = os.path.join(PROJ, "build", "ab")
BASE = os.path.join(OUT, "base8.SC2Map")


def read(n):
    return open(os.path.join(A, n), encoding="utf-8").read()


ENTRY_HEAD = '''include "TriggerLibs/NativeLib"

void InitGlobals ()
{
}

void InitLibs ()
{
    libNtve_InitLib();
}

void InitTriggers ()
{
%s
}

void InitMap ()
{
    InitLibs();
    InitGlobals();
    InitTriggers();
%s
}
'''


def build(tag, modules, triggers_call="", map_call=""):
    text = "".join(read(m) for m in modules)
    text += ENTRY_HEAD % (triggers_call, map_call)
    gx = os.path.join(OUT, "%s.galaxy" % tag)
    open(gx, "w", encoding="utf-8", newline="\n").write(text)
    mp = os.path.join(OUT, "%s.SC2Map" % tag)
    r = subprocess.run([sys.executable, "-m", "analysis.editor_agent", "replace",
                        BASE, "MapScript.galaxy", gx, mp], cwd=PROJ, capture_output=True, text=True)
    lint = subprocess.run([sys.executable, "-m", "analysis.galaxy_lint", gx, "--entry", ""],
                          cwd=PROJ, capture_output=True, text=True)
    print("%-10s bytes=%-6d replace=%d  lint=%s" %
          (tag, len(text.encode()), r.returncode,
           "OK" if lint.returncode == 0 else "FAIL"))
    if lint.returncode != 0:
        print(lint.stdout.rstrip()[:600])
    return mp


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    if which in ("all", "a"):
        build("b1_bus", ["core_bus.galaxy"], "", "    abInitGame();" if False else "")
    if which in ("all", "b"):
        build("b2_bus_round", ["core_bus.galaxy", "round_loop.galaxy"], "",
              "    abInitGame();\n    abInitRoundTimer();")
    if which in ("all", "c"):
        build("b3_plus_shop", ["core_bus.galaxy", "round_loop.galaxy", "shop.galaxy"], "",
              "    abInitGame();\n    abInitShop();\n    abInitRoundTimer();")
    if which in ("all", "d"):
        build("b4_full", ["core_bus.galaxy", "round_loop.galaxy", "shop.galaxy", "sample_card.galaxy"],
              "", "    abInitAll();")
