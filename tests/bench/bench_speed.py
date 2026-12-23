"""속도 세팅별 초당 살핌 횟수, CPU, 알아채기 최대 시간을 잰다(클릭 없음).

움직이는 시험 창을 범위 위에 띄워(화면이 계속 바뀌게) 앱과 같은 길(찍기 → 동시 찾기 → 쉬기)로 돈다.
예: python tests/bench/bench_speed.py <이미지 폴더> [초]
"""
import glob, os, subprocess, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 저장소 맨 위
sys.path.insert(0, os.path.join(ROOT, "src"))
from image_click_macro.backend import config, capture, imageio  # noqa: E402
from image_click_macro.backend.runner import Runner, Target  # noqa: E402

capture.set_dpi_aware()
folder = sys.argv[1]
secs = float(sys.argv[2]) if len(sys.argv) > 2 else 8
region = (100, 110, 590, 305)
tmpls = [imageio.imread(p) for p in sorted(glob.glob(os.path.join(folder, "*.png")))]
targets = [Target(f"t{i}", t, 0.9) for i, t in enumerate(tmpls)]
ncpu = os.cpu_count()

# 범위 위에 60Hz 로 색이 바뀌는 창(화면이 계속 바뀌는 게임 상황을 흉내)
anim = subprocess.Popen([sys.executable, "-c", f"""
import tkinter as tk, ctypes
ctypes.windll.shcore.SetProcessDpiAwareness(2)
r=tk.Tk(); r.overrideredirect(True); r.attributes('-topmost',True); r.geometry('{region[2]}x{region[3]}+{region[0]}+{region[1]}')
c=tk.Canvas(r,width={region[2]},height={region[3]},highlightthickness=0); c.pack(); n=[0]
def t():
    n[0]=(n[0]+7)%256; c.configure(bg='#%02x%02x%02x'%(n[0],255-n[0],(n[0]*3)%256)); r.after(16,t)
t(); r.after({int(secs * 6 * 1000 + 8000)}, r.destroy); r.mainloop()
"""])
time.sleep(1.5)
print(f"cpu {ncpu} 논리 코어, 이미지 {len(tmpls)}개, 범위 {region}, 세팅마다 {secs:g}초")
try:
    for key in ["light", "balanced", "fast", "veryfast"]:
        p = config.PRESETS[key]
        r = Runner(region, targets, p["interval_ms"], 0, 1, 0, False)
        cap = capture.Capture(region)
        n = 0; scan = 0.0; worst = 0.0
        w0, c0 = time.perf_counter(), time.process_time()
        while time.perf_counter() - w0 < secs:
            _, ms, _ = r.scan(cap)
            scan += ms; worst = max(worst, ms); n += 1
            if p["interval_ms"]:
                time.sleep(p["interval_ms"] / 1000)
        wall, cpu = time.perf_counter() - w0, time.process_time() - c0
        cap.close()
        if r.pool:
            r.pool.shutdown()
        # 알아채기 최대: 바뀐 직후를 막 놓친 경우 = 한 바퀴(찍기+찾기) + 쉬는 간격 + 다음 찍기+찾기
        per = wall / n * 1000
        print(f"{key:9s}: 초당 {n / wall:5.1f}번, 찍기+찾기 평균 {scan / n:4.1f}ms(최대 {worst:4.1f}), "
              f"CPU 한 코어의 {cpu / wall * 100:5.1f}% (전체의 {cpu / wall * 100 / ncpu:4.1f}%), "
              f"알아채기 최대 약 {per + scan / n:4.0f}ms")
finally:
    anim.kill()
