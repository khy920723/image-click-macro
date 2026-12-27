"""화면 모습: 색·글꼴·여백·상태색(밝게/어둡게), sv-ttk 적용, 어두운 제목 줄, 창 아이콘.

규칙은 docs/design/ui-guide.md '색·글꼴·여백·상태' 참고.
"""
from __future__ import annotations

import ctypes
import logging
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont
from tkinter import ttk

FAMILY = "맑은 고딕"
BODY = (FAMILY, 10)
BOLD = (FAMILY, 10, "bold")
SMALL = (FAMILY, 9)
START = (FAMILY, 13, "bold")

GAP = 8      # 여백은 8px 배수
PAD = 16

# 상태: (아이콘, 색 이름). 색만으로 구분하지 않고 아이콘과 글자를 함께 쓴다.
STATUS_ICONS = {"idle": "●", "run": "▶", "stop": "■", "error": "!"}


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str          # 창·카드 바탕(sv-ttk 와 같은 값)
    text: str
    sub: str         # 보조 글
    border: str
    accent: str      # 강조(시작 버튼·단계 번호)
    warn: str        # 목록의 '매크로 멈추기' 줄
    off: str         # 목록의 꺼진 줄
    danger: str      # 범위 그리기 네모
    chips: dict      # 상태 -> (바탕, 글자)


PALETTES = {
    "light": Palette(
        name="light", bg="#fafafa", text="#1c1c1c", sub="#5f6368", border="#e5e5e5", accent="#005fb8",
        warn="#8a5300", off="#6e6e6e", danger="#c42b1c",
        chips={"idle": ("#eeeeee", "#1c1c1c"), "run": ("#dff6dd", "#0b6a0b"),
               "stop": ("#fff4ce", "#7a4a00"), "error": ("#fde7e9", "#b3261e")}),
    "dark": Palette(
        name="dark", bg="#1c1c1c", text="#fafafa", sub="#a8a8a8", border="#2f2f2f", accent="#57c8ff",
        warn="#f0b45a", off="#8c8c8c", danger="#ff6b6b",
        chips={"idle": ("#2d2d2d", "#fafafa"), "run": ("#1e3a1e", "#7ddc70"),
               "stop": ("#433519", "#fce100"), "error": ("#442726", "#ff99a4")}),
}

_current = PALETTES["light"]


def current() -> Palette:
    return _current


def system_prefers_dark() -> bool:
    """Windows 설정의 '앱 모드'가 어둡게인지. 읽지 못하면 밝게."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except (ImportError, OSError):
        return False


def resolve(setting: str) -> str:
    """설정 값(auto/light/dark)을 실제 모습(light/dark)으로."""
    if setting in PALETTES:
        return setting
    return "dark" if system_prefers_dark() else "light"


def contrast(a: str, b: str) -> float:
    """WCAG 대비(1~21)."""
    def lum(color: str) -> float:
        parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, bl = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]
        return 0.2126 * r + 0.7152 * g + 0.0722 * bl
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def apply(root: tk.Tk, mode: str) -> Palette:
    """sv-ttk 모습을 입히고 글꼴을 맑은 고딕으로 바꾼다. 모습을 바꿀 때마다 다시 부른다."""
    global _current
    import sv_ttk

    pal = _current = PALETTES[mode]
    sv_ttk.set_theme(mode, root)
    root.update_idletasks()        # sv-ttk 가 색을 다시 칠한 뒤에 덧입힌다

    # sv-ttk 는 Segoe UI 를 픽셀 크기로 쓴다. 한글과 화면 배율을 위해 맑은 고딕(pt)으로 바꾼다.
    for name, size, weight in (("Caption", 9, "normal"), ("Body", 10, "normal"), ("BodyStrong", 10, "bold"),
                               ("BodyLarge", 11, "normal"), ("Subtitle", 13, "bold")):
        tkfont.nametofont(f"SunValley{name}Font", root=root).configure(family=FAMILY, size=size, weight=weight)
    root.configure(bg=pal.bg)

    style = ttk.Style(root)
    style.configure(".", font=BODY)
    style.configure("TButton", padding=(12, 2))
    style.configure("Start.Accent.TButton", font=START, padding=(20, 6))
    style.configure("Sub.TLabel", foreground=pal.sub, font=SMALL)
    style.configure("Head.TLabel", font=BOLD)
    style.configure("Step.TLabel", foreground=pal.accent, font=(FAMILY, 12, "bold"))
    row = tkfont.Font(root=root, font=BODY).metrics("linespace") + 8
    style.configure("Treeview", rowheight=row, font=BODY)
    style.configure("Treeview.Heading", font=SMALL, foreground=pal.sub)
    # 머리글을 칸마다 상자로 그리지 않고 평평하게
    style.layout("Treeview.Heading", [("Treeheading.padding", {"sticky": "nswe", "children": [
        ("Treeheading.text", {"sticky": "we"})]})])
    style.configure("Treeview.Heading", padding=(4, 6))
    return pal


def dark_titlebar(win: tk.Misc, dark: bool) -> None:
    """창 제목 줄 밝기를 맞춘다(Windows 10 20H1 이상). 안 되면 그대로 둔다."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):      # DWMWA_USE_IMMERSIVE_DARK_MODE (19: 옛 Windows 10)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value),
                                                          ctypes.sizeof(value)) == 0:
                break
        # 떠 있는 창의 제목 줄을 바로 다시 그리게 한다(Windows 10 은 활성 표시를 다시 그려야 바뀐다).
        user32 = ctypes.windll.user32
        active = user32.GetForegroundWindow() == hwnd
        user32.SendMessageW(hwnd, 0x0086, int(not active), 0)   # WM_NCACTIVATE: 반대로 했다가 되돌린다
        user32.SendMessageW(hwnd, 0x0086, int(active), 0)
        # SWP_NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED. 이것까지 해야 앞에 없는 창도 하얗게 남지 않는다.
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0037)
    except Exception:
        logging.info("창 제목 줄 밝기를 바꾸지 못함", exc_info=True)


def make_icon(root: tk.Misc, running: bool) -> tk.PhotoImage:
    """창·작업 표시줄 아이콘(직접 그림). 평소: 파란 과녁, 실행 중: 초록 ▶."""
    size = 32
    img = tk.PhotoImage(master=root, width=size, height=size)
    base = "#0f7b0f" if running else "#005fb8"
    for y in range(size):
        for x in range(size):
            dx, dy = x + 0.5 - size / 2, y + 0.5 - size / 2
            # 둥근 네모 밖은 비워 둔다
            cx, cy = max(abs(dx) - 9, 0), max(abs(dy) - 9, 0)
            if cx * cx + cy * cy > 49:
                continue
            if running:
                white = -5 <= dx <= 9 and abs(dy) <= (9 - dx) * 0.65
            else:
                d = (dx * dx + dy * dy) ** 0.5
                white = d <= 3.5 or 7.5 <= d <= 11
            img.put("#ffffff" if white else base, (x, y))
    return img
