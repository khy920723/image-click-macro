"""화면 배율 맞추기(DPI)와 화면 영역 찍기."""
from __future__ import annotations

import ctypes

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
