"""실제 클릭 점검: 대상 창을 띄우고, 매크로를 켜서 F8 로 시작/멈춤 한 뒤, 눌린 순서와 씹힘을 본다.

사용: python tests/e2e/e2e_check.py <매크로 실행 명령...>
예:   python tests/e2e/e2e_check.py ../builds/dist/image-click-macro/image-click-macro.exe
      python tests/e2e/e2e_check.py .venv/Scripts/python.exe src/main.py
환경 변수 CHECK_DIR: 점검 자료 폴더(그 안의 appdata 를 매크로의 LOCALAPPDATA 로 쓴다).
  기본은 <본 저장소>/../builds/e2e. git worktree 에서 돌려도 본 저장소 옆을 쓴다.
"""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # 저장소 맨 위
sys.path.insert(0, os.path.join(ROOT, "src"))
from image_click_macro.backend import capture, imageio  # noqa: E402

capture.set_dpi_aware()

HERE = os.path.dirname(os.path.abspath(__file__))


def main_repo_root():
    """본 저장소 맨 위. git worktree 에서 돌려도 .git 공용 폴더의 부모를 돌려준다(git 이 없으면 ROOT)."""
    try:
        common = subprocess.run(
            ["git", "-C", ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        common = ""
    return os.path.dirname(os.path.abspath(common)) if common else ROOT


# 저장소 밖. worktree 에서 돌려도 본 저장소 옆 builds\e2e
CHECK = os.environ.get("CHECK_DIR") or os.path.join(main_repo_root(), "..", "builds", "e2e")
CHECK = os.path.abspath(CHECK)
APPDATA = os.path.join(CHECK, "appdata")
DATA = os.path.join(APPDATA, "image-click-macro")
RUN_SEC = float(os.environ.get("RUN_SEC", "3"))
EXPECTED = [1, 2, 0, 3, 5, 4, 6, 7, 8]


def press_f8():
    user32 = ctypes.windll.user32
    VK_F8 = 0x77
    user32.keybd_event(VK_F8, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(VK_F8, 0, 2, 0)


def main():
    cmd = sys.argv[1:]
    shutil.rmtree(DATA, ignore_errors=True)
    os.makedirs(os.path.join(DATA, "images"), exist_ok=True)
    info_p = os.path.join(CHECK, "target_info.json")
    if os.path.exists(info_p):
        os.remove(info_p)
    target = subprocess.Popen([sys.executable, os.path.join(HERE, "click_target.py"), CHECK])
    for _ in range(100):
        if os.path.exists(info_p):
            break
        time.sleep(0.1)
    time.sleep(0.3)
    info = json.load(open(info_p, encoding="utf-8"))
    cx, cy, cw, ch = info["canvas"]
    with capture.screen_grabber() as sct:
        shot = capture.grab(sct, (cx, cy, cw, ch))
    files = {}
    for x, y, w, h, k in info["marks"]:
        if k in files:
            continue
        fn = f"mark_{k}.png"
        imageio.imwrite(os.path.join(DATA, "images", fn), shot[y - cy:y - cy + h, x - cx:x - cx + w])
        files[k] = fn
    settings = {
        "region": [cx - 10, cy - 10, cw + 20, ch + 20],
        "interval_ms": 300, "gap_ms": int(os.environ.get("GAP", "30")), "hold_ms": int(os.environ.get("HOLD", "40")),
        "move_wait_ms": int(os.environ.get("MOVE", "10")), "restore_cursor": True,
        "speed_preset": os.environ.get("PRESET", "custom"),
        "images": [{"file": files["A"], "name": "주황 상자", "threshold": 0.9, "enabled": True,
                    "same_spot_clicks": int(os.environ.get("SAME", "1")),
                    "fixed_mode": os.environ.get("FIX_A", "off"), "fixed_seconds": float(os.environ.get("FIX_SEC", "1")),
                    "fixed_exclusive": os.environ.get("FIX_EXC", "1") == "1",
                    "fixed_clicks": int(os.environ.get("FIX_N", "1"))},
                   {"file": files["B"], "name": "파란 원", "threshold": 0.9, "enabled": True,
                    "action": "stop" if os.environ.get("STOP_B") == "1" else "click",
                    "same_spot_clicks": int(os.environ.get("SAME_B", os.environ.get("SAME", "1")))}],
    }
    json.dump(settings, open(os.path.join(DATA, "settings.json"), "w", encoding="utf-8"), ensure_ascii=False)

    env = dict(os.environ, LOCALAPPDATA=APPDATA)
    macro = subprocess.Popen(cmd, env=env)
    time.sleep(float(os.environ.get("BOOT_SEC", "4")))
    def cpu_sec():
        import ctypes.wintypes as wt
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, macro.pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        c, e, kt, ut = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut))
        k32.CloseHandle(h)
        return sum((f.dwHighDateTime << 32 | f.dwLowDateTime) for f in (kt, ut)) / 1e7
    t_start = time.perf_counter()
    cpu0 = cpu_sec()
    press_f8()
    time.sleep(RUN_SEC)
    cpu1, t_end = cpu_sec(), time.perf_counter()
    press_f8()
    time.sleep(1.0)
    alive = macro.poll() is None
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(macro.pid)], capture_output=True)
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(target.pid)], capture_output=True)
    time.sleep(0.5)

    rows = [l.split() for l in open(os.path.join(CHECK, "target_clicks.log"), encoding="utf-8")]
    downs = [(float(t), int(m)) for t, k, m in rows if k == "down"]
    ups = [r for r in rows if r[1] == "up"]
    seq = [m for _, m in downs]
    rounds = [seq[i:i + 9] for i in range(0, len(seq), 9)]
    full = [r for r in rounds if len(r) == 9]
    ok_order = all(r == EXPECTED for r in full)
    gaps = [b[0] - a[0] for a, b in zip(downs, downs[1:])]
    in_round_gaps = [g for i, g in enumerate(gaps) if (i + 1) % 9 != 0]
    print(json.dumps({
        "macro_alive_until_end": alive,
        "cpu_one_core_pct": round((cpu1 - cpu0) / (t_end - t_start) * 100, 1),
        "down": len(downs), "up": len(ups), "missed_marks": seq.count(-1),
        "rounds_full": len(full), "rounds_partial": len(rounds) - len(full),
        "order_ok": ok_order, "first_round": rounds[0] if rounds else None,
        "first_click_after_f8_ms": round((downs[0][0] - t_start) * 1000) if downs else None,
        "click_gap_ms_min_max": [round(min(in_round_gaps) * 1000), round(max(in_round_gaps) * 1000)]
        if in_round_gaps else None,
    }, ensure_ascii=False, indent=1))
    log = os.path.join(DATA, "logs", "app.log")
    if os.path.exists(log):
        print("--- app.log 끝부분")
        print("".join(open(log, encoding="utf-8").readlines()[-6:]))


if __name__ == "__main__":
    main()
