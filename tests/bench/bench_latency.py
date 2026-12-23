"""세팅별 '나타난 뒤 알아채기까지' 실제 지연을 잰다(클릭 없음).

시험 창이 범위 안에 표식 그림을 무작위 때에 띄우고, 띄운 시각(QPC)을 파일에 적는다.
매크로 쪽은 앱과 같은 길(찍기 → 동시 찾기 → 쉬기)로 돌며 표식을 처음 찾은 시각을 적는다.
예: python tests/bench/bench_latency.py [세팅별 횟수]
"""
import os, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 저장소 맨 위
sys.path.insert(0, os.path.join(ROOT, "src"))
import numpy as np  # noqa: E402
from image_click_macro.backend import config, capture  # noqa: E402
from image_click_macro.backend.runner import Runner, Target  # noqa: E402

capture.set_dpi_aware()
N = int(sys.argv[1]) if len(sys.argv) > 1 else 25
region = (100, 110, 590, 305)
mark = np.zeros((60, 60, 3), np.uint8); mark[:] = (0, 140, 255); mark[15:45, 15:45] = (255, 255, 255)
log = os.path.join(tempfile.gettempdir(), "latency_shown.txt")
show = subprocess.Popen([sys.executable, "-c", f"""
import tkinter as tk, ctypes, random, time
ctypes.windll.shcore.SetProcessDpiAwareness(2)
r=tk.Tk(); r.overrideredirect(True); r.attributes('-topmost',True); r.geometry('{region[2]}x{region[3]}+{region[0]}+{region[1]}')
c=tk.Canvas(r,width={region[2]},height={region[3]},highlightthickness=0,bg='#204020'); c.pack()
f=open(r'{log}','w')
def on():
    x=random.randint(0,{region[2]}-60); y=random.randint(0,{region[3]}-60)
    c.create_rectangle(x,y,x+59,y+59,fill='#ff8c00',outline='',tags='m'); c.create_rectangle(x+15,y+15,x+44,y+44,fill='#ffffff',outline='',tags='m')
    r.update_idletasks(); r.update(); f.write('%.6f\\n'%time.perf_counter()); f.flush(); r.after(250,off)
def off():
    c.delete('m'); r.after(random.randint(200,450),on)
r.after(800,on); r.mainloop()
"""])
time.sleep(1.5)
print(f"표식이 나타난 뒤 처음 찾기까지 지연 (세팅마다 {N}번, 범위 {region})")
try:
    for key in ["light", "balanced", "fast", "veryfast"]:
        p = config.PRESETS[key]
        r = Runner(region, [Target("m", mark, 0.9)], p["interval_ms"], 0, 1, 0, False)
        cap = capture.Capture(region)
        seen = []; was = False
        start_lines = sum(1 for _ in open(log))
        while len(seen) < N:
            hits, _, _ = r.scan(cap)
            now = time.perf_counter()
            if hits and not was:
                seen.append(now)
            was = bool(hits)
            if p["interval_ms"]:
                time.sleep(p["interval_ms"] / 1000)
        cap.close()
        shown = [float(l) for l in open(log)][start_lines - 1:]
        lat = []
        for t in seen:
            prev = [s for s in shown if s <= t]
            if prev:
                lat.append((t - prev[-1]) * 1000)
        lat = sorted(lat)[1:]   # 첫 번은 재기 시작 전에 떠 있던 것일 수 있어 뺀다
        print(f"{key:9s}: 평균 {sum(lat) / len(lat):5.1f}ms, 가운데 {lat[len(lat) // 2]:5.1f}ms, "
              f"최대 {lat[-1]:5.1f}ms")
finally:
    show.kill()
