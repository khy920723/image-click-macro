"""살피는 간격별 초당 살핌 횟수와 CPU 사용률을 잰다(클릭 없음, 실제 화면을 찍어 찾기만).

예: python tools/bench_speed.py <이미지 폴더> 8
"""
import glob, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from image_click_macro import core  # noqa: E402

core.set_dpi_aware()
folder = sys.argv[1]
secs = float(sys.argv[2]) if len(sys.argv) > 2 else 8
region = (100, 110, 590, 305)
tmpls = [core.imread(p) for p in sorted(glob.glob(os.path.join(folder, "*.png")))]
ncpu = os.cpu_count()
print(f"cpu {ncpu} 논리 코어, 이미지 {len(tmpls)}개, 범위 {region}")
for interval_ms in [0, 10, 30, 60, 100, 150, 200, 300]:
    with core.screen_grabber() as sct:
        n = 0; scan = 0.0
        w0, c0 = time.perf_counter(), time.process_time()
        while time.perf_counter() - w0 < secs:
            t = time.perf_counter()
            screen = core.grab(sct, region)
            small = core._small(screen)
            for i, tm in enumerate(tmpls):
                core.find_all(screen, tm, 0.9, i, small_screen=small)
            scan += time.perf_counter() - t
            n += 1
            if interval_ms:
                time.sleep(interval_ms / 1000)
        wall, cpu = time.perf_counter() - w0, time.process_time() - c0
    print(f"간격 {interval_ms:3d}ms: 초당 {n / wall:5.1f}번, 찾기 평균 {scan / n * 1000:4.1f}ms, "
          f"CPU 한 코어의 {cpu / wall * 100:5.1f}% (전체의 {cpu / wall * 100 / ncpu:4.1f}%), "
          f"나타난 뒤 알아채기까지 최대 약 {scan / n * 1000 + interval_ms:4.0f}ms")
