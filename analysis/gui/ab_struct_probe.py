# struct 写法变体：定位到底是花括号位置、字段名还是 trigger 字段
import os, sys

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
sys.path.insert(0, PROJ)
OUT = os.path.join(PROJ, "build", "ab")
from analysis.gui import ab_probe as P  # noqa: E402

INC = 'include "TriggerLibs/NativeLib"'
ENTRY = ["void InitGlobals ()", "{", "}",
         "void InitLibs ()", "{", "    libNtve_InitLib();", "}",
         "void InitTriggers ()", "{", "}",
         "void InitMap ()", "{", "    InitLibs();", "    InitGlobals();", "    InitTriggers();", "}"]

CASES = {
    # 原样：花括号换行
    "v0_asis": ["struct abHeroEvent", "{", "    int eventId;", "    trigger t;", "    int heroId;", "};"],
    # 花括号同行（官方风格）
    "v1_inline": ["struct abHeroEvent {", "    int eventId;", "    trigger t;", "    int heroId;", "};"],
    # 换行 + 改字段名 t
    "v2_field": ["struct abHeroEvent", "{", "    int eventId;", "    trigger evTrig;", "    int heroId;", "};"],
    # 换行 + 无 trigger 字段
    "v3_notrig": ["struct abHeroEvent", "{", "    int eventId;", "    int heroId;", "};"],
    # 官方风格：同行 + 字段名 t
    "v4_both": ["struct abHeroEvent {", "    int eventId;", "    trigger evTrig;", "    int heroId;", "};"],
}


def main():
    only = sys.argv[1:] or list(CASES)
    for tag in only:
        blocks = CASES[tag]
        text = "\n".join([INC] + blocks + ENTRY) + "\n"
        p = os.path.join(OUT, "%s.galaxy" % tag)
        open(p, "w", encoding="utf-8", newline="\n").write(text)
        v = P.probe(p, tag, wait=15.0, tries=1)
        print(">>> %-10s %5dB  %s" % (tag, len(text.encode()), v), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
