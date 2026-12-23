"""전역 단축키(F8). 다른 창이 앞에 있어도 눌림을 받는다."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_NOREPEAT = 0x4000
VK_F8 = 0x77


class GlobalHotkey:
    def __init__(self, vk: int, callback, hotkey_id: int = 1):
        self.vk = vk
        self.callback = callback
        self.hotkey_id = hotkey_id
        self.thread_id = 0
        self.ok = False
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> bool:
        self._thread.start()
        self._ready.wait(2)
        return self.ok

    def _loop(self) -> None:
        self.thread_id = kernel32.GetCurrentThreadId()
        self.ok = bool(user32.RegisterHotKey(None, self.hotkey_id, MOD_NOREPEAT, self.vk))
        self._ready.set()
        if not self.ok:
            return
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam == self.hotkey_id:
                try:
                    self.callback()
                except Exception:
                    pass
        user32.UnregisterHotKey(None, self.hotkey_id)

    def stop(self) -> None:
        if self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
