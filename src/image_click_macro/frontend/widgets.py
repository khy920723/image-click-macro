"""화면에서 같이 쓰는 작은 도구: 그림 변환, 마우스 설명 풍선."""
from __future__ import annotations

import base64
import tkinter as tk

import cv2


def to_photo(bgr) -> tk.PhotoImage:
    ok, png = cv2.imencode(".png", bgr)
    return tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode("ascii"))


class Tip:
    """마우스를 올리면 잠시 뒤 설명을 띄운다."""

    def __init__(self, widget, text: str):
        self.w, self.text, self.top, self.job = widget, text, None, None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _e=None):
        self._hide()
        self.job = self.w.after(450, self._show)

    def _show(self):
        x = self.w.winfo_rootx() + 10
        y = self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.top = tk.Toplevel(self.w)
        self.top.wm_overrideredirect(True)
        self.top.attributes("-topmost", True)
        tk.Label(self.top, text=self.text, bg="#ffffe6", relief="solid", bd=1, justify="left",
                 wraplength=320, padx=6, pady=3).pack()
        self.top.geometry(f"+{x}+{y}")

    def _hide(self, _e=None):
        if self.job:
            self.w.after_cancel(self.job)
            self.job = None
        if self.top:
            self.top.destroy()
            self.top = None
