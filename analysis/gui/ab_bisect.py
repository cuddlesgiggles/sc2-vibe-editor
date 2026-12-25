# 逐模块注入，定位哪段 Galaxy 让编辑器加载失败
import os, subprocess, sys, tempfile
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
ASSETS = os.path.join(PROJ, ".workbuddy-ai", "skills", "sc2-autobattler", "assets", "galaxy")
BASE = os.path.join(PROJ, "build", "ab", "base8.SC2Map")
OUT = os.path.join(PROJ, "build", "ab")


def compose(names, init=True):
    parts = []
    for n in names:
        with open(os.path.join(ASSETS, n), encoding="utf-8") as fh:
            parts.append(fh.read())
    text = "\n".join(parts)
    if init:
        text += "\nvoid InitMap(bool testConds, bool runActions)\n{\n    abInitAll();\n}\n"
    return text


def build(tag, names, init=True):
    gx = os.path.join(OUT, "v_%s.galaxy" % tag)
    with open(gx, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(compose(names, init))
    mp = os.path.join(OUT, "v_%s.SC2Map" % tag)
    r = subprocess.run([sys.executable, "-m", "analysis.editor_agent", "replace",
                        BASE, "MapScript.galaxy", gx, mp], cwd=PROJ, capture_output=True, text=True)
    if r.returncode != 0:
        print(tag, "replace FAIL", r.stderr[-300:])
        return None
    return mp


def opens(mp):
    r = subprocess.run([sys.executable, "-m", "analysis.editor_agent", "verify-editor-open", mp,
                        "--timeout", "80"], cwd=PROJ, capture_output=True, text=True)
    out = r.stdout
    return '"ok": true' in out, out


CASES = {
    "bus": ["core_bus.galaxy"],
    "round": ["round_loop.galaxy"],
    "shop": ["shop.galaxy"],
    "card": ["sample_card.galaxy"],
}

for tag, names in CASES.items():
    mp = build(tag, names, init=(tag != "card"))
    if not mp:
        continue
    ok, out = opens(mp)
    print("%-6s -> %s" % (tag, "OPEN" if ok else "FAIL"))
    if not ok:
        import json
        try:
            d = json.loads(out)
            print("   windows:", d.get("window_titles"))
        except Exception:
            print("   raw:", out[:200])
