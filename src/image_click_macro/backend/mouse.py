"""마우스 옮기기와 누르기(SendInput), 정밀 대기."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time

user32 = ctypes.windll.user32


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
