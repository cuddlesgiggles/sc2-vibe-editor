# DXGI 截图工具（cmd 版）
import subprocess, sys, glob, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
os.chdir(r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui')
ff = glob.glob(r'C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe')[0]
out = sys.argv[1] if len(sys.argv) > 1 else 'snap.png'
r = subprocess.run([ff, '-y', '-f', 'lavfi', '-i', 'ddagrab=framerate=2',
                    '-vf', 'hwdownload,format=bgra', '-frames:v', '1', out],
                   capture_output=True, text=True)
print('rc', r.returncode, 'ok' if os.path.exists(out) else 'FAIL', os.path.getsize(out) if os.path.exists(out) else '')
from PIL import Image
im = Image.open(out)
im.thumbnail((1280, 720))
small = out.replace('.png', '_s.png')
im.save(small)
print(small)
