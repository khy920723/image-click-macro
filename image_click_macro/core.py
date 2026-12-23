"""화면 캡처, 이미지 찾기, 클릭 순서 정하기, 마우스 클릭."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from dataclasses import dataclass

import cv2
import numpy as np

user32 = ctypes.windll.user32


def set_dpi_aware() -> None:
    """좌표를 실제 화면 픽셀로 맞춘다(배율 125% 등에서 어긋나지 않게)."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass


# ---------------------------------------------------------------- 이미지 파일

def imread(path: str) -> np.ndarray:
    """한글 경로도 읽는다. BGR 3채널로 돌려준다."""
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError(f"이미지를 읽지 못했습니다: {path}")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    return np.ascontiguousarray(img)


def imwrite(path: str, img: np.ndarray) -> None:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("PNG로 저장하지 못했습니다")
    buf.tofile(path)


# ---------------------------------------------------------------- 화면 캡처

def screen_grabber():
    """mss 캡처 객체(새 이름 MSS 가 있으면 그것을 쓴다)."""
    import mss
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def virtual_screen() -> tuple[int, int, int, int]:
    """모든 모니터를 합친 화면 (x, y, w, h)."""
    return (
        user32.GetSystemMetrics(76),
        user32.GetSystemMetrics(77),
        user32.GetSystemMetrics(78),
        user32.GetSystemMetrics(79),
    )


def grab(sct, region: tuple[int, int, int, int]) -> np.ndarray:
    """region=(x, y, w, h) 를 BGR 배열로 찍는다. sct 는 mss.mss() 객체."""
    x, y, w, h = region
    shot = sct.grab({"left": int(x), "top": int(y), "width": int(w), "height": int(h)})
    arr = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
    return np.ascontiguousarray(arr[:, :, :3])


class Capture:
    """영역 찍기(GDI, 590×305 에서 약 17ms. 화면이 바뀐 뒤 받기까지 약 13ms).

    시험해 보고 쓰지 않은 것(2026-12-23):
    - DXGI 화면 복제(dxcam): 찍기는 1.5ms 지만 화면이 바뀐 뒤 받기까지 25~29ms 로 GDI 보다 늦다.
    - 찍기 스레드로 미리 찍어 두기: 누르는 쪽과 다퉈 같은 시간에 누른 수가 20% 넘게 줄었다.
    """

    def __init__(self, region):
        self.region = tuple(int(v) for v in region)
        self.sct = screen_grabber()

    def grab(self) -> np.ndarray:
        return grab(self.sct, self.region)

    def close(self) -> None:
        self.sct.close()


# ---------------------------------------------------------------- 찾기

@dataclass
class Hit:
    cx: int          # 영역 안에서의 가운데 x
    cy: int          # 영역 안에서의 가운데 y
    w: int
    h: int
    score: float
    index: int       # 몇 번째 등록 이미지인지


def _match(screen: np.ndarray, tmpl: np.ndarray) -> np.ndarray:
    if float(tmpl.std()) < 2.0:
        # 단색 이미지는 상관계수가 정의되지 않아 차이 방식으로 본다.
        res = 1.0 - cv2.matchTemplate(screen, tmpl, cv2.TM_SQDIFF_NORMED)
    else:
        res = cv2.matchTemplate(screen, tmpl, cv2.TM_CCOEFF_NORMED)
    return np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)


def _peaks(res: np.ndarray, tw: int, th: int, threshold: float) -> list[tuple[int, int, float]]:
    """threshold 이상이면서 이웃보다 높은 점들, 겹치는 것은 높은 것 하나만."""
    if res.size == 0 or float(res.max()) < threshold:
        return []
    kw = max(3, (tw // 2) | 1)
    kh = max(3, (th // 2) | 1)
    peaks = cv2.dilate(res, cv2.getStructuringElement(cv2.MORPH_RECT, (kw, kh)))
    ys, xs = np.where((res >= threshold) & (res >= peaks))
    if len(xs) == 0:
        return []
    scores = res[ys, xs]
    order = np.argsort(-scores)
    picked: list[tuple[int, int, float]] = []
    min_dx = max(1, int(tw * 0.6))
    min_dy = max(1, int(th * 0.6))
    for i in order:
        x, y = int(xs[i]), int(ys[i])
        if any(abs(x - px) < min_dx and abs(y - py) < min_dy for px, py, _ in picked):
            continue
        picked.append((x, y, float(scores[i])))
        if len(picked) >= 500:
            break
    return picked


_small_cache: dict = {}
COARSE = 0.5          # 축소 탐색 배율
COARSE_MIN = 24       # 이보다 작은 이미지는 축소하지 않는다
COARSE_SLACK = 0.15   # 축소 화면에서는 일치도가 조금 낮게 나오므로 그만큼 낮춰 후보를 잡는다


def _small(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    return cv2.resize(img, (max(1, int(w * COARSE)), max(1, int(h * COARSE))), interpolation=cv2.INTER_AREA)


def _small_tmpl(tmpl: np.ndarray) -> np.ndarray:
    key = id(tmpl)
    hit = _small_cache.get(key)
    if hit is None or hit[0] is not tmpl:
        hit = (tmpl, _small(tmpl))
        _small_cache[key] = hit
    return hit[1]


def find_all(screen: np.ndarray, tmpl: np.ndarray, threshold: float, index: int = 0,
             small_screen: np.ndarray | None = None) -> list[Hit]:
    """screen 안에서 tmpl 과 threshold 이상 닮은 곳을 모두 찾는다(겹치는 것은 하나로).

    큰 이미지는 반으로 줄인 화면에서 후보를 먼저 찾고, 원래 크기로 후보 주변만 다시 맞춰 본다.
    결과 일치도는 항상 원래 크기 기준이다.
    """
    th, tw = tmpl.shape[:2]
    sh, sw = screen.shape[:2]
    if sh < th or sw < tw:
        return []
    if min(th, tw) < COARSE_MIN:
        picked = _peaks(_match(screen, tmpl), tw, th, threshold)
    else:
        ss = small_screen if small_screen is not None else _small(screen)
        st = _small_tmpl(tmpl)
        if ss.shape[0] < st.shape[0] or ss.shape[1] < st.shape[1]:
            return []
        cands = _peaks(_match(ss, st), st.shape[1], st.shape[0], threshold - COARSE_SLACK)
        m = int(round(1 / COARSE)) + 2
        picked = []
        for cx, cy, _ in cands:
            x0 = max(0, int(cx / COARSE) - m)
            y0 = max(0, int(cy / COARSE) - m)
            x1 = min(sw, int(cx / COARSE) + m + tw)
            y1 = min(sh, int(cy / COARSE) + m + th)
            sub = screen[y0:y1, x0:x1]
            if sub.shape[0] < th or sub.shape[1] < tw:
                continue
            r = _match(sub, tmpl)
            _, mx, _, loc = cv2.minMaxLoc(r)
            if mx >= threshold:
                x, y = x0 + loc[0], y0 + loc[1]
                if not any(abs(x - px) < tw * 0.6 and abs(y - py) < th * 0.6 for px, py, _ in picked):
                    picked.append((x, y, float(mx)))
    return [Hit(x + tw // 2, y + th // 2, tw, th, s, index) for x, y, s in picked]


def best_score(screen: np.ndarray, tmpl: np.ndarray) -> float:
    """가장 닮은 곳의 일치도(0~1). 일치 기준을 맞출 때 참고용."""
    th, tw = tmpl.shape[:2]
    if screen.shape[0] < th or screen.shape[1] < tw:
        return 0.0
    return float(_match(screen, tmpl).max())


def order_hits(hits: list[Hit]) -> list[Hit]:
    """왼쪽 위부터 오른쪽 아래로: 위에서부터 줄을 나누고, 줄 안에서는 왼쪽부터."""
    if not hits:
        return []
    by_y = sorted(hits, key=lambda h: (h.cy, h.cx))
    rows: list[list[Hit]] = []
    row_top = None
    tol = 0
    for h in by_y:
        if row_top is None or h.cy - row_top > tol:
            rows.append([h])
            row_top = h.cy
            tol = max(2, h.h // 2)
        else:
            rows[-1].append(h)
            tol = max(tol, h.h // 2)
    out: list[Hit] = []
    for r in rows:
        out.extend(sorted(r, key=lambda h: h.cx))
    return out


# ---------------------------------------------------------------- 클릭

INPUT_MOUSE = 0
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("_pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


def _send_mouse(flags: int) -> None:
    inp = INPUT(type=INPUT_MOUSE)
    inp.u.mi = MOUSEINPUT(0, 0, 0, flags, 0, 0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def precise_sleep(sec: float) -> None:
    """짧은 대기도 정확하게(time.sleep 은 15ms 단위로 늦어질 수 있다)."""
    if sec <= 0:
        return
    end = time.perf_counter() + sec
    if sec > 0.02:
        time.sleep(sec - 0.015)
    while time.perf_counter() < end:
        pass


def cursor_pos() -> tuple[int, int]:
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def move_to(x: int, y: int) -> None:
    user32.SetCursorPos(int(x), int(y))


def click(x: int, y: int, move_wait_ms: int = 10, hold_ms: int = 40) -> None:
    """(x, y)로 옮긴 뒤 왼쪽 단추를 눌렀다 뗀다. 누름 시간을 두어 씹히지 않게 한다."""
    move_to(x, y)
    precise_sleep(move_wait_ms / 1000)
    _send_mouse(MOUSEEVENTF_LEFTDOWN)
    precise_sleep(hold_ms / 1000)
    _send_mouse(MOUSEEVENTF_LEFTUP)
