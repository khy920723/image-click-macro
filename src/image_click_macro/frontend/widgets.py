"""화면에서 같이 쓰는 작은 도구: 그림 변환, 설명 풍선, 테마를 따르는 알림·질문·이름 입력 창."""
from __future__ import annotations

import base64
import tkinter as tk
from tkinter import ttk

import cv2

from . import theme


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
        widget.bind("<Destroy>", self._hide, add="+")

    def _schedule(self, _e=None):
        self._hide()
        self.job = self.w.after(450, self._show)

    def _show(self):
        pal = theme.current()
        x = self.w.winfo_rootx() + 10
        y = self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.top = tk.Toplevel(self.w)
        self.top.wm_overrideredirect(True)
        self.top.attributes("-topmost", True)
        tk.Label(self.top, text=self.text, bg=pal.chips["idle"][0], fg=pal.text, bd=0, highlightthickness=1,
                 highlightbackground=pal.sub, justify="left", font=theme.SMALL, wraplength=320,
                 padx=8, pady=4).pack()
        self.top.geometry(f"+{x}+{y}")

    def _hide(self, _e=None):
        if self.job:
            self.w.after_cancel(self.job)
            self.job = None
        if self.top:
            self.top.destroy()
            self.top = None


def dialog_window(parent: tk.Misc, title: str) -> tk.Toplevel:
    """테마 바탕색과 제목 줄을 입힌 빈 대화 창(아직 잡지 않는다)."""
    pal = theme.current()
    dlg = tk.Toplevel(parent)
    dlg.title(title)
    dlg.configure(bg=pal.bg)
    dlg.transient(parent)
    dlg.resizable(False, False)
    theme.dark_titlebar(dlg, pal.name == "dark")
    return dlg


def _run_modal(parent: tk.Misc, dlg: tk.Toplevel, focus: tk.Misc) -> None:
    """부모 위에 띄우고 닫힐 때까지 기다린다. 다른 대화 창이 잡고 있었으면 돌려준다."""
    dlg.update_idletasks()
    x = parent.winfo_rootx() + max(0, (parent.winfo_width() - dlg.winfo_reqwidth()) // 2)
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - dlg.winfo_reqheight()) // 3)
    dlg.geometry(f"+{x}+{y}")
    previous = dlg.grab_current()
    dlg.wait_visibility()
    dlg.grab_set()
    focus.focus_force()
    dlg.wait_window()
    if previous is not None and previous.winfo_exists():
        previous.grab_set()


def _ensure_visible(parent: tk.Misc) -> None:
    """부모 창이 내려가 있으면 알림이 함께 숨으므로 먼저 올린다."""
    top = parent.winfo_toplevel()
    if top.state() in ("iconic", "withdrawn"):
        top.deiconify()
        top.update_idletasks()


def message(parent: tk.Misc, title: str, text: str, kind: str = "info") -> bool:
    """kind: info / error(확인 버튼), ask(예·아니요, 예면 True)."""
    _ensure_visible(parent)
    pal = theme.current()
    dlg = dialog_window(parent, title)
    result = [False]
    frm = ttk.Frame(dlg, padding=theme.PAD)
    frm.pack(fill="both", expand=True)
    icon, color = {"info": ("i", pal.accent), "error": ("!", pal.chips["error"][1]),
                   "ask": ("?", pal.accent)}[kind]
    tk.Label(frm, text=icon, bg=pal.bg, fg=color, font=(theme.FAMILY, 18, "bold"), width=2).grid(
        row=0, column=0, sticky="n")
    ttk.Label(frm, text=text, wraplength=360, justify="left").grid(row=0, column=1, sticky="w", padx=(theme.GAP, 0))
    bf = ttk.Frame(frm)
    bf.grid(row=1, column=0, columnspan=2, sticky="e", pady=(theme.PAD, 0))

    def close(value: bool):
        result[0] = value
        dlg.destroy()

    ok = ttk.Button(bf, text="예" if kind == "ask" else "확인", style="Accent.TButton", command=lambda: close(True))
    ok.pack(side="left")
    if kind == "ask":
        ttk.Button(bf, text="아니요", command=lambda: close(False)).pack(side="left", padx=(theme.GAP, 0))
    dlg.bind("<Return>", lambda e: close(True))
    dlg.bind("<Escape>", lambda e: close(False))
    _run_modal(parent, dlg, ok)
    return result[0]


def ask_name(parent: tk.Misc, title: str, prompt: str, initial: str) -> str | None:
    """이름 한 줄을 받는다. 취소하면 None."""
    _ensure_visible(parent)
    dlg = dialog_window(parent, title)
    result: list = [None]
    frm = ttk.Frame(dlg, padding=theme.PAD)
    frm.pack(fill="both", expand=True)
    ttk.Label(frm, text=prompt).pack(anchor="w")
    value = tk.StringVar(dlg, initial)
    entry = ttk.Entry(frm, textvariable=value, width=36)
    entry.pack(fill="x", pady=theme.GAP)
    entry.select_range(0, "end")
    bf = ttk.Frame(frm)
    bf.pack(anchor="e")

    def ok():
        result[0] = value.get()
        dlg.destroy()

    ttk.Button(bf, text="확인", style="Accent.TButton", command=ok).pack(side="left")
    ttk.Button(bf, text="취소", command=dlg.destroy).pack(side="left", padx=(theme.GAP, 0))
    dlg.bind("<Return>", lambda e: ok())
    dlg.bind("<Escape>", lambda e: dlg.destroy())
    _run_modal(parent, dlg, entry)
    return result[0]
