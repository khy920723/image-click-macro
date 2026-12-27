"""화면: ① 찾을 범위 ② 누를 이미지 ③ 시작/멈춤(F8), 고급 설정, 진행 기록. 모습 값은 theme.py."""
from __future__ import annotations

import logging
import os
import queue
import re
import time
import tkinter as tk
from collections import deque
from tkinter import filedialog, font as tkfont, ttk

import cv2

from ..backend import config, capture, imageio, matcher
from ..backend.hotkey import VK_F8, GlobalHotkey
from ..backend.runner import Runner, Target
from .. import __version__ as VERSION
from . import theme
from .widgets import Tip, ask_name, dialog_window, message, to_photo

APP_TITLE = "이미지 클릭 매크로"
RUNNING_TITLE = f"▶ 실행 중 · {APP_TITLE}"
GAP, PAD = theme.GAP, theme.PAD


def card(parent, **kw) -> ttk.Frame:
    """테두리로 묶은 구역."""
    return ttk.Frame(parent, style="Card.TFrame", padding=GAP, **kw)


def card_header(parent, title: str, step: str = "", hint: str = "") -> ttk.Frame:
    f = ttk.Frame(parent)
    f.pack(fill="x")
    if step:
        ttk.Label(f, text=step, style="Step.TLabel").pack(side="left", padx=(0, GAP))
    ttk.Label(f, text=title, style="Head.TLabel").pack(side="left")
    if hint:
        ttk.Label(f, text=hint, style="Sub.TLabel").pack(side="left", padx=(GAP, 0))
    return f


def thumbnail_box(parent, width: int, height: int) -> tk.Frame:
    """크기가 고정된 테두리 상자(안에 그림을 넣는다)."""
    pal = theme.current()
    box = tk.Frame(parent, width=width, height=height, bg=pal.bg, highlightthickness=1,
                   highlightbackground=pal.border)
    box.pack_propagate(False)
    return box


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.s = config.load()
        if self.s.region[2] <= 0 or self.s.region[3] <= 0:
            self.s.region = list(capture.virtual_screen())
        self.runner: Runner | None = None
        self.q: queue.Queue = queue.Queue()
        self.cache: dict[str, object] = {}     # 파일 이름 -> 이미지 배열
        self._loading_thr = False
        self._preview = None
        self._ov_img = None
        self.status = ("idle", "멈춰 있어요")   # (theme.STATUS_ICONS 의 상태, 글)
        self.log_lines: deque = deque(maxlen=200)
        self.log_open = False
        self.section_grow = 0         # 숫자·기록을 펼치며 창을 늘린 높이
        self.numbers_open = False

        # 화면을 다시 만들어도(밝기 바꿈) 남아야 하는 값
        self.v_region = [tk.StringVar(value=str(v)) for v in self.s.region]
        self.v_region_text = tk.StringVar()
        for v in self.v_region:
            v.trace_add("write", lambda *a: self._update_region_text())
        self._update_region_text()
        self.v_interval = tk.StringVar(value=str(self.s.interval_ms))
        self.v_gap = tk.StringVar(value=str(self.s.gap_ms))
        self.v_hold = tk.StringVar(value=str(self.s.hold_ms))
        self.v_move = tk.StringVar(value=str(self.s.move_wait_ms))
        self.v_restore = tk.BooleanVar(value=self.s.restore_cursor)
        self.v_preset = tk.StringVar(value=self.s.speed_preset)
        self.v_speed_label = tk.StringVar(value=self._speed_button_text())
        self.v_pvinfo = tk.StringVar()
        self.v_log_last = tk.StringVar()

        self.pal = theme.apply(root, theme.resolve(self.s.theme))
        self.title = f"{APP_TITLE} v{VERSION}"
        root.title(self.title)
        self.icon_idle = theme.make_icon(root, running=False)
        self.icon_run = theme.make_icon(root, running=True)
        root.iconphoto(True, self.icon_idle)
        self._build()
        self._refresh_tree()
        theme.dark_titlebar(root, self.pal.name == "dark")

        self.hotkey = GlobalHotkey(VK_F8, lambda: self.q.put(("toggle", None)))
        if not self.hotkey.start():
            self.log("F8 키를 쓸 수 없어요. 다른 프로그램이 쓰고 있어요. '시작' 버튼으로 시작하고 멈춰 주세요.")
        else:
            self.log("준비됐어요. ① 범위를 정하고 ② 누를 이미지를 등록한 뒤 ③ 시작(F8)을 눌러 주세요.")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(50, self.poll)

    # ------------------------------------------------------------ 화면 구성
    def _build(self) -> None:
        self.main = main = ttk.Frame(self.root, padding=(12, GAP))
        main.pack(fill="both", expand=True)
        # 아래쪽(기록, ③ 시작)을 먼저 놓아야 창이 낮아도 가려지지 않는다. 남는 높이는 ② 목록이 쓴다.
        self._build_log(main)
        self._build_start(main)
        self._build_region(main)
        self._build_images(main)
        self._update_sel_buttons()
        self._update_start_button()
        self._set_status(*self.status)

    def _build_region(self, main) -> None:
        c = card(main)
        c.pack(side="top", fill="x")
        head = card_header(c, "어디에서 찾을까요?", step="①")
        ttk.Label(head, textvariable=self.v_region_text, style="Sub.TLabel").pack(side="right")
        r = ttk.Frame(c)
        r.pack(fill="x", pady=(4, 0))
        b = ttk.Button(r, text="마우스로 범위 그리기", command=lambda: self.pick_area("region"))
        b.pack(side="left")
        Tip(b, "화면이 잠시 멈춘 사진으로 바뀌어요. 찾을 곳을 마우스로 끌어 네모를 그려 주세요.")
        b = ttk.Button(r, text="모니터 전체", command=self.full_screen)
        b.pack(side="left", padx=GAP)
        Tip(b, "모니터 화면 전체에서 찾아요. 범위가 넓을수록 조금 느려져요.")
        self.btn_numbers = ttk.Button(r, command=self.toggle_numbers)
        self.btn_numbers.pack(side="left")
        Tip(self.btn_numbers, "왼쪽·위·가로·세로를 픽셀 숫자로 직접 고쳐요.")
        ttk.Label(r, text="이 범위 안에서만 찾아요.", style="Sub.TLabel").pack(side="left", padx=(GAP, 0))
        self.f_numbers = ttk.Frame(c)
        for i, lab in enumerate(["왼쪽 X", "위쪽 Y", "가로", "세로"]):
            ttk.Label(self.f_numbers, text=lab).pack(side="left", padx=(0 if i == 0 else PAD, 4))
            ttk.Entry(self.f_numbers, textvariable=self.v_region[i], width=6).pack(side="left")
        ttk.Label(self.f_numbers, text="픽셀", style="Sub.TLabel").pack(side="left", padx=(GAP, 0))
        self._show_numbers()

    def _show_numbers(self) -> None:
        if self.numbers_open:
            self.f_numbers.pack(fill="x", pady=(GAP, 0))
        else:
            self.f_numbers.pack_forget()
        self.btn_numbers.configure(text="숫자 접기" if self.numbers_open else "숫자로 고치기")

    def toggle_numbers(self) -> None:
        before = self._window_height()
        self.numbers_open = not self.numbers_open
        self._show_numbers()
        self._resize_for_sections(before)

    def _update_region_text(self) -> None:
        try:
            x, y, w, h = [int(v.get()) for v in self.v_region]
            self.v_region_text.set(f"왼쪽 {x} · 위 {y} · {w}×{h} 픽셀")
        except ValueError:
            self.v_region_text.set("범위 숫자를 확인해 주세요")

    def _build_images(self, main) -> None:
        c = card(main)
        c.pack(side="top", fill="both", expand=True, pady=(GAP, 0))
        head = card_header(c, "무엇을 찾아서 누를까요?", step="②")
        b = ttk.Button(head, text="＋ 이미지 파일 불러오기", command=self.add_files)
        b.pack(side="right")
        Tip(b, "PNG·JPG 같은 그림 파일을 골라 등록해요. 여러 개를 한꺼번에 골라도 돼요.")
        b = ttk.Button(head, text="＋ 화면에서 잘라 등록", command=lambda: self.pick_area("crop"))
        b.pack(side="right", padx=GAP)
        Tip(b, "지금 화면에서 누를 대상을 마우스로 끌어 네모로 잘라 등록해요.")

        # 아래 줄을 먼저 놓아야 창이 낮을 때 목록이 줄고 이 줄은 남는다.
        foot = ttk.Frame(c)
        foot.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Label(foot, text="보이면 왼쪽 위부터 차례로 눌러요. 줄을 두 번 누르면 설정이 열려요.",
                  style="Sub.TLabel").pack(side="left")
        b = ttk.Button(foot, text="찾아보기 (누르지 않음)", command=self.test_once)
        b.pack(side="right")
        Tip(b, "켜진 이미지가 지금 범위 안에 몇 개 보이는지, 얼마나 닮았는지만 알려 줘요. "
               "닮음 기준을 정할 때 써 주세요.")

        body = ttk.Frame(c)
        body.pack(side="top", fill="both", expand=True, pady=(4, 0))
        side = ttk.Frame(body)
        side.pack(side="right", fill="y", padx=(GAP, 0))
        cols = ("use", "name", "act", "thr", "how", "last")
        self.tree = ttk.Treeview(body, columns=cols, show="headings", height=4, selectmode="browse")
        # 열 너비는 배율에 따라 커지는 글꼴로 잰다. (열, 제목, 들어갈 가장 긴 글)
        body_font = tkfont.Font(root=self.root, font=theme.BODY)
        head_font = tkfont.Font(root=self.root, font=theme.SMALL)
        for col, t, sample in zip(cols, ["켜짐", "이름", "찾으면", "닮음 기준", "누르는 방식", "찾은 수"],
                                  ["켜짐", "확인 버튼(끝나면 멈춤)", "누르기", "100%", "찾은 자리를 3초 연타", "9999"]):
            w = max(head_font.measure(t), body_font.measure(sample)) + 20
            anchor = "w" if col in ("name", "how") else "center"
            self.tree.heading(col, text=t, anchor=anchor)
            self.tree.column(col, width=w, minwidth=w // 2 if col == "how" else w, anchor=anchor,
                             stretch=col in ("name", "how"))
        self.tree.tag_configure("off", foreground=self.pal.off)
        self.tree.tag_configure("stop", foreground=self.pal.warn)
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        self.tree.bind("<Double-1>", lambda e: self.edit_image())

        self.sel_buttons = []
        for text, cmd, tip, pady in [     # 버튼을 아래부터 먼저 놓는다(창이 낮으면 미리보기가 먼저 줄어든다)
                ("삭제", self.delete_image, "목록에서 지워요.", (GAP, 0)),
                ("잠시 끄기", self.toggle_use, "끄면 지우지 않고 잠시 쉬게 해요(찾지 않아요).", (2, 0)),
                ("설정 바꾸기", self.edit_image, "이름, 찾았을 때 할 일, 닮음 기준, 누르는 방식, 그림을 바꿔요.", 0)]:
            b = ttk.Button(side, text=text, command=cmd)
            b.pack(side="bottom", fill="x", pady=pady)
            Tip(b, tip)
            self.sel_buttons.insert(0, b)     # [설정 바꾸기, 잠시 끄기, 삭제]
        # 이름 글을 그림 칸보다 먼저 놓는다(창이 낮으면 그림 칸이 먼저 줄어들고 이름은 남는다)
        ttk.Label(side, textvariable=self.v_pvinfo, style="Sub.TLabel", justify="center", anchor="center",
                  wraplength=max(144, head_font.measure("확인 버튼 · 100×100") + 8)).pack(side="bottom", fill="x", pady=2)
        box = thumbnail_box(side, 144, 80)      # 그림 크기에 따라 창이 늘었다 줄었다 하지 않게
        box.pack()
        self.preview = tk.Label(box, bg=self.pal.bg, fg=self.pal.sub, font=theme.SMALL)
        self.preview.pack(fill="both", expand=True)
        self._show_preview(None)

    def _build_start(self, main) -> None:
        c = card(main)
        c.pack(side="bottom", fill="x", pady=(GAP, 0))
        head = card_header(c, "시작하기", step="③")
        b = ttk.Button(head, textvariable=self.v_speed_label, command=self.open_advanced)
        b.pack(side="right")
        Tip(b, "누르는 속도, 마우스 동작, 화면 밝기를 바꿔요. 보통은 그대로 두면 돼요.")
        r = ttk.Frame(c)
        r.pack(fill="x", pady=(4, 0))
        self.btn = ttk.Button(r, style="Start.Accent.TButton", command=self.toggle, width=13)
        self.btn.pack(side="left")
        sf = ttk.Frame(r)
        sf.pack(side="left", padx=(PAD, 0), fill="x", expand=True)
        self.chip = tk.Frame(sf, padx=12, pady=4)
        self.chip.pack(anchor="w")
        self.chip_icon = tk.Label(self.chip, font=theme.BOLD, width=2)
        self.chip_icon.pack(side="left", anchor="n")
        self.chip_text = tk.Label(self.chip, font=theme.BOLD, justify="left", wraplength=520)
        self.chip_text.pack(side="left")
        self.hint = ttk.Label(sf, style="Sub.TLabel")
        self.hint.pack(anchor="w", pady=(2, 0))

    def _set_status(self, kind: str, text: str) -> None:
        """상태 칸: 색 + 아이콘 + 글자."""
        self.status = (kind, text)
        bg, fg = self.pal.chips[kind]
        self.chip.configure(bg=bg)
        self.chip_icon.configure(text=theme.STATUS_ICONS[kind], bg=bg, fg=fg)
        self.chip_text.configure(text=text, bg=bg, fg=fg)
        if kind == "error":        # 할 일은 상태 바로 아래 줄에
            self.hint.configure(text="진행 기록을 펼쳐 확인해 주세요.", foreground=fg)

    def _update_start_button(self) -> None:
        """켜진 이미지가 없으면 시작 버튼을 잠그고 이유를 알린다(F8 로 시작할 때의 검사는 start 에 있다)."""
        running = self.runner is not None
        ready = running or any(e.enabled for e in self.s.images)
        self.btn.configure(text="■  멈춤  (F8)" if running else "▶  시작  (F8)",
                           state="normal" if ready else "disabled")
        if ready:
            text = "F8 키로 언제든 시작·멈춤. 시작하면 이 창은 작업 표시줄로 내려가요."
        elif not self.s.images:
            text = "누를 이미지를 먼저 등록해 주세요."
        else:
            text = "켜진 이미지가 없어요. 이미지를 다시 켜 주세요."
        self.hint.configure(text=text, foreground=self.pal.sub if ready else self.pal.warn)

    SPEED_NAMES = {"custom": "직접 입력", "light": "가벼움", "balanced": "균형", "fast": "빠름", "veryfast": "매우 빠름"}

    def _speed_label(self) -> str:
        return f"속도: {self.SPEED_NAMES.get(self.s.speed_preset, '직접 입력')}"

    def _speed_button_text(self) -> str:
        return f"고급 설정 · {self._speed_label()}  ›"

    def open_advanced(self) -> None:
        if self.runner:
            return
        dlg = dialog_window(self.root, "고급 설정 - 누르는 속도와 화면")
        frm = ttk.Frame(dlg, padding=PAD)
        frm.pack(fill="both", expand=True)
        old = [v.get() for v in (self.v_interval, self.v_gap, self.v_hold, self.v_move)] + [self.v_restore.get()]
        old_preset = self.v_preset.get()
        v_theme = tk.StringVar(dlg, self.s.theme)
        # 세팅 고르기
        pf = card(frm)
        pf.pack(fill="x")
        card_header(pf, "세팅 고르기")
        preset_grid = grid = ttk.Frame(pf)
        grid.pack(fill="x", pady=(4, 0))
        presets = [("custom", "직접 입력", "아래 값을 직접 정해요."),
                   ("light", "가벼움", "컴퓨터를 가장 적게 써요. 1초에 약 6번, 알아채기 평균 0.1초(최대 0.2초)"),
                   ("balanced", "균형", "반응과 컴퓨터 사용의 균형. 1초에 약 19번, 평균 0.04초(최대 0.06초)"),
                   ("fast", "빠름", "쉬지 않고 살펴요. 1초에 약 58번, 평균 0.02초. 컴퓨터를 많이 써요"),
                   ("veryfast", "매우 빠름", "빠름 + 누르기 사이 쉼 없음(약 36% 더 눌러요). 컴퓨터를 가장 많이 써요")]
        for r, (key, name, desc) in enumerate(presets):
            ttk.Radiobutton(grid, text=name, value=key, variable=self.v_preset).grid(row=r, column=0, sticky="w")
            ttk.Label(grid, text=desc, style="Sub.TLabel", wraplength=720, justify="left").grid(
                row=r, column=1, sticky="w", padx=(GAP, 0))
        # 값
        vf = card(frm)
        vf.pack(fill="x", pady=(GAP, 0))
        card_header(vf, "누르는 속도", hint="직접 입력일 때 고쳐요")
        grid = ttk.Frame(vf)
        grid.pack(fill="x", pady=(4, 0))
        entries = []
        items = [("화면을 다시 살피는 간격", self.v_interval, "한 바퀴 다 누른 뒤 다음에 화면을 볼 때까지"),
                 ("누르기와 누르기 사이", self.v_gap, "한 곳을 누르고 다음 곳을 누르기까지"),
                 ("버튼을 누르고 있는 시간", self.v_hold, "눌렀다 떼기까지. 클릭이 씹히면 늘려 주세요"),
                 ("마우스를 옮긴 뒤 기다림", self.v_move, "마우스를 옮기고 누르기 전까지")]
        for r, (lab, var, hint) in enumerate(items):
            ttk.Label(grid, text=lab).grid(row=r, column=0, sticky="e", pady=2)
            en = ttk.Entry(grid, textvariable=var, width=6)
            en.grid(row=r, column=1, padx=(GAP, 4), pady=2)
            entries.append(en)
            ttk.Label(grid, text="ms").grid(row=r, column=2, sticky="w")
            ttk.Label(grid, text=hint, style="Sub.TLabel").grid(row=r, column=3, sticky="w", padx=(GAP, 0))
        ttk.Checkbutton(vf, text="누른 뒤 마우스를 원래 자리로 돌려놓기", variable=self.v_restore).pack(anchor="w")
        ttk.Label(vf, text="1000ms = 1초. 숫자가 작을수록 빨리 누르지만 컴퓨터를 더 써요. "
                           "고정 세팅을 고르면 값이 채워지고 잠겨요.", style="Sub.TLabel").pack(anchor="w")
        # 화면 밝기
        tf = card(frm)
        tf.pack(fill="x", pady=(GAP, 0))
        card_header(tf, "화면 밝기")
        row = ttk.Frame(tf)
        row.pack(fill="x", pady=(4, 0))
        for value, text in (("auto", "자동 (Windows 설정 따라가기)"), ("light", "밝게"), ("dark", "어둡게")):
            ttk.Radiobutton(row, text=text, value=value, variable=v_theme).pack(side="left", padx=(0, PAD))
        bf = ttk.Frame(frm)
        bf.pack(fill="x", pady=(PAD, 0))

        def on_preset(*_):
            key = self.v_preset.get()
            vals = config.PRESETS.get(key)
            if vals:
                for v, k in zip((self.v_interval, self.v_gap, self.v_hold, self.v_move),
                                ("interval_ms", "gap_ms", "hold_ms", "move_wait_ms")):
                    v.set(str(vals[k]))
            for en in entries:
                en.configure(state="normal" if key == "custom" else "disabled")
        trace_id = self.v_preset.trace_add("write", on_preset)
        on_preset()

        def ok():
            if self.save_form(parent=dlg):
                self.s.theme = v_theme.get()
                config.save(self.s)
                self.log(f"고급 설정을 저장했어요: {self._speed_label()} (살피는 간격 {self.s.interval_ms}, "
                         f"사이 {self.s.gap_ms}, 누름 {self.s.hold_ms}, 옮긴 뒤 {self.s.move_wait_ms} ms)")
                close()
                mode = theme.resolve(self.s.theme)
                if mode != self.pal.name:
                    self.apply_theme(mode)

        def cancel():
            self.v_preset.set(old_preset)
            for v, o in zip((self.v_interval, self.v_gap, self.v_hold, self.v_move, self.v_restore), old):
                v.set(o)
            close()

        def defaults():
            d = config.Settings()
            self.v_preset.set("custom")
            for v, o in zip((self.v_interval, self.v_gap, self.v_hold, self.v_move),
                            (d.interval_ms, d.gap_ms, d.hold_ms, d.move_wait_ms)):
                v.set(str(o))
            self.v_restore.set(d.restore_cursor)
            v_theme.set(d.theme)

        def close():
            self.v_preset.trace_remove("write", trace_id)
            dlg.grab_release()
            dlg.destroy()

        ttk.Button(bf, text="처음 값으로", command=defaults).pack(side="left")
        ttk.Button(bf, text="취소", command=cancel).pack(side="right")
        ttk.Button(bf, text="저장", command=ok, style="Accent.TButton").pack(side="right", padx=GAP)
        dlg.bind("<Return>", lambda e: ok())
        dlg.bind("<Escape>", lambda e: cancel())
        dlg.protocol("WM_DELETE_WINDOW", cancel)
        dlg.update_idletasks()
        if dlg.winfo_reqheight() > dlg.winfo_screenheight() - 80:
            # 화면이 낮으면(배율 150% 등) 세팅을 두 줄로 놓고, 고른 세팅의 설명만 보인다
            for child in preset_grid.winfo_children():
                child.destroy()
            descs = {key: desc for key, _, desc in presets}
            v_desc = tk.StringVar(dlg, descs.get(self.v_preset.get(), ""))
            for i, (key, name, _) in enumerate(presets):
                ttk.Radiobutton(preset_grid, text=name, value=key, variable=self.v_preset).grid(
                    row=i // 3, column=i % 3, sticky="w", padx=(0, PAD))
            ttk.Label(preset_grid, textvariable=v_desc, style="Sub.TLabel").grid(
                row=2, column=0, columnspan=3, sticky="w")
            desc_id = self.v_preset.trace_add("write", lambda *_: v_desc.set(descs.get(self.v_preset.get(), "")))
            dlg.bind("<Destroy>", lambda e: e.widget is dlg and self.v_preset.trace_remove("write", desc_id))
        self._place_dialog(dlg)
        dlg.grab_set()

    def fit_to_screen(self) -> None:
        """창이 화면 아래로 넘치면 위로 올리고, 그래도 크면 높이를 줄인다(② 목록이 줄어든다)."""
        self.root.update_idletasks()
        m = re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", self.root.geometry())
        if not m:
            return
        w, h, x, y = (int(v) for v in m.groups())
        limit = self.root.winfo_screenheight() - 80
        if y + h > limit:
            self.root.geometry(f"{w}x{min(h, limit)}+{x}+{max(0, limit - min(h, limit))}")

    def _place_dialog(self, dlg: tk.Toplevel) -> None:
        """본 창 위에 놓는다. 화면 아래로 잘리지 않게 올린다."""
        dlg.update_idletasks()
        x = max(0, min(self.root.winfo_rootx() + 30, dlg.winfo_screenwidth() - dlg.winfo_reqwidth() - 16))
        y = max(0, min(self.root.winfo_rooty() + 20, dlg.winfo_screenheight() - dlg.winfo_reqheight() - 80))
        dlg.geometry(f"+{x}+{y}")
        theme.dark_titlebar(dlg, self.pal.name == "dark")

    def apply_theme(self, mode: str) -> None:
        """화면 밝기를 바꾸고 본 창을 다시 만든다(입력 값·기록·상태는 남긴다)."""
        sel = self.selected()
        self.pal = theme.apply(self.root, mode)
        self.main.destroy()
        self._build()
        self._refresh_tree(select=sel)
        theme.dark_titlebar(self.root, mode == "dark")

    def _update_sel_buttons(self) -> None:
        i = self.selected()
        st = "normal" if i is not None else "disabled"
        for b in self.sel_buttons:
            b.configure(state=st)
        off = i is not None and not self.s.images[i].enabled
        self.sel_buttons[1].configure(text="다시 켜기" if off else "잠시 끄기")

    # ------------------------------------------------------------ 기록
    def _build_log(self, main) -> None:
        f = ttk.Frame(main)
        f.pack(side="bottom", fill="x", pady=(GAP, 0))
        head = ttk.Frame(f)
        head.pack(fill="x")
        self.btn_log = ttk.Button(head, command=self.toggle_log)
        self.btn_log.pack(side="left")
        self.log_summary = ttk.Label(head, textvariable=self.v_log_last, style="Sub.TLabel", width=1,
                                     cursor="hand2")
        self.log_summary.pack(side="left", fill="x", expand=True, padx=(GAP, 0))
        self.log_summary.bind("<Button-1>", lambda e: self.toggle_log())
        self.log_summary.bind("<Configure>", lambda e: self._update_log_summary())
        self.log_body = ttk.Frame(f)
        self.logbox = tk.Text(self.log_body, height=4, width=1, state="disabled", wrap="word",
                              bg=self.pal.bg, fg=self.pal.text, font=theme.SMALL, relief="flat",
                              highlightthickness=1, highlightbackground=self.pal.border,
                              highlightcolor=self.pal.border, padx=8, pady=4)
        sb = ttk.Scrollbar(self.log_body, orient="vertical", command=self.logbox.yview)
        sb.pack(side="right", fill="y")
        self.logbox.pack(side="left", fill="both", expand=True)
        self.logbox.configure(yscrollcommand=sb.set)
        self._show_log()

    def _show_log(self) -> None:
        self.btn_log.configure(text="진행 기록 ▾" if self.log_open else "진행 기록 ▸")
        if self.log_open:
            self.logbox.configure(state="normal")
            self.logbox.delete("1.0", "end")
            self.logbox.insert("end", "\n".join(self.log_lines))
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
            self.log_body.pack(fill="x", pady=(4, 0))
        else:
            self.log_body.pack_forget()
        self._update_log_summary()

    def toggle_log(self) -> None:
        before = self._window_height()
        self.log_open = not self.log_open
        self._show_log()
        self._resize_for_sections(before)

    def _window_height(self) -> int:
        self.root.update_idletasks()
        return self.root.winfo_height()

    def _resize_for_sections(self, before: int) -> None:
        """펼친 것(범위 숫자·진행 기록)의 높이만큼 창을 늘리고, 접으면 되돌린다. 화면 높이까지만 늘린다."""
        self.root.update_idletasks()
        m = re.match(r"(\d+)x\d+\+(-?\d+)\+(-?\d+)", self.root.geometry())
        if self.root.state() != "normal" or not m:
            return
        w, x, y = (int(v) for v in m.groups())
        limit = self.root.winfo_screenheight() - 80          # 제목 줄과 작업 표시줄 몫
        base = before - self.section_grow
        for lines in (4, 2):          # 화면에 다 안 들어가면 기록 칸을 두 줄로 줄인다
            self.logbox.configure(height=lines)
            self.root.update_idletasks()
            extra = 0
            if self.numbers_open:
                extra += self.f_numbers.winfo_reqheight() + GAP
            if self.log_open:
                extra += self.log_body.winfo_reqheight() + 4
            if base + extra <= limit:
                break
        height = min(base + extra, max(base, limit))
        self.section_grow = height - base
        y = max(0, min(y, limit - height))
        self.root.geometry(f"{w}x{height}+{x}+{y}")

    def _update_log_summary(self) -> None:
        """접었을 때는 마지막 한 줄만. 칸보다 길면 …로 줄인다(펼치면 다 보인다)."""
        text = "" if self.log_open or not self.log_lines else self.log_lines[-1].replace("\n", " ")
        width = self.log_summary.winfo_width() - 8
        if text and width > 50:
            font = tkfont.Font(root=self.root, font=theme.SMALL)
            if font.measure(text) > width:
                while text and font.measure(text + "…") > width:
                    text = text[:-1]
                text += "…"
        self.v_log_last.set(text)

    def log(self, msg: str) -> None:
        logging.info(msg)
        line = time.strftime("%H:%M:%S ") + msg
        self.log_lines.append(line)
        if self.log_open:
            self.logbox.configure(state="normal")
            self.logbox.insert("end", ("\n" if self.logbox.index("end-1c") != "1.0" else "") + line)
            lines = int(self.logbox.index("end-1c").split(".")[0])
            if lines > 200:
                self.logbox.delete("1.0", f"{lines - 199}.0")
            self.logbox.see("end")
            self.logbox.configure(state="disabled")
        self._update_log_summary()

    # ------------------------------------------------------------ 영역
    def full_screen(self) -> None:
        for var, v in zip(self.v_region, capture.virtual_screen()):
            var.set(str(v))
        self.save_form(quiet=True)

    def pick_area(self, purpose: str) -> None:
        if self.runner:
            return
        self.root.withdraw()
        self.root.after(300, lambda: self._open_overlay(purpose))

    def _open_overlay(self, purpose: str) -> None:
        vx, vy, vw, vh = capture.virtual_screen()
        try:
            with capture.screen_grabber() as sct:
                shot = capture.grab(sct, (vx, vy, vw, vh))
        except Exception as e:
            self.root.deiconify()
            message(self.root, APP_TITLE, f"화면을 찍지 못했어요: {e}", "error")
            return
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{vw}x{vh}{vx:+d}{vy:+d}")
        top.attributes("-topmost", True)
        pal = self.pal
        cv = tk.Canvas(top, width=vw, height=vh, highlightthickness=0, cursor="crosshair")
        cv.pack()
        self._ov_img = to_photo(shot)
        cv.create_image(0, 0, anchor="nw", image=self._ov_img)
        msg = "찾을 범위를 마우스로 끌어 네모로 그려 주세요" if purpose == "region" else "등록할 대상을 마우스로 끌어 네모로 감싸 주세요"
        tid = cv.create_text(vw // 2, 32, text=msg + "   (Esc: 취소)", fill=pal.text,
                             font=(theme.FAMILY, 13, "bold"))
        bb = cv.bbox(tid)
        cv.tag_lower(cv.create_rectangle(bb[0] - PAD, bb[1] - GAP, bb[2] + PAD, bb[3] + GAP, fill=pal.bg,
                                         outline=pal.accent, width=2), tid)
        state = {"x0": 0, "y0": 0, "rect": None}

        def press(e):
            state["x0"], state["y0"] = e.x, e.y
            if state["rect"]:
                cv.delete(state["rect"])
            state["rect"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline=pal.danger, width=2)

        def motion(e):
            if state["rect"]:
                cv.coords(state["rect"], state["x0"], state["y0"], e.x, e.y)

        def finish(rect):
            top.grab_release()
            top.destroy()
            self._ov_img = None
            self.root.deiconify()
            self.root.lift()
            if rect:
                self._area_done(purpose, rect, shot, vx, vy)

        def release(e):
            x0, x1 = sorted((state["x0"], e.x))
            y0, y1 = sorted((state["y0"], e.y))
            x0, y0 = max(0, x0), max(0, y0)
            x1, y1 = min(vw, x1), min(vh, y1)
            if x1 - x0 < 4 or y1 - y0 < 4:
                return
            finish((x0, y0, x1, y1))

        cv.bind("<ButtonPress-1>", press)
        cv.bind("<B1-Motion>", motion)
        cv.bind("<ButtonRelease-1>", release)
        top.bind("<Escape>", lambda e: finish(None))
        top.focus_force()
        top.grab_set()

    def _area_done(self, purpose, rect, shot, vx, vy) -> None:
        x0, y0, x1, y1 = rect
        if purpose == "region":
            for var, v in zip(self.v_region, (vx + x0, vy + y0, x1 - x0, y1 - y0)):
                var.set(str(v))
            self.save_form(quiet=True)
            self.log(f"찾을 범위를 정했어요: 왼쪽 {vx + x0}, 위쪽 {vy + y0}, {x1 - x0}×{y1 - y0}")
        elif purpose.startswith("replace:"):
            i = int(purpose.split(":", 1)[1])
            if 0 <= i < len(self.s.images):
                self._replace_image(i, shot[y0:y1, x0:x1].copy())
                self.edit_image(i)
        else:
            crop = shot[y0:y1, x0:x1].copy()
            default = f"이미지 {len(self.s.images) + 1}"
            name = ask_name(self.root, APP_TITLE, "이 이미지의 이름을 정해 주세요 (예: 확인 버튼)", default)
            if name is None:
                return
            self._add_image(crop, name.strip() or default)

    # ------------------------------------------------------------ 이미지 목록
    def _new_file_name(self) -> str:
        base = time.strftime("img_%Y%m%d_%H%M%S")
        n = 0
        while True:
            fn = f"{base}_{n}.png"
            if not os.path.exists(os.path.join(config.images_dir(), fn)):
                return fn
            n += 1

    def _add_image(self, img, name: str, open_options: bool = True) -> None:
        fn = self._new_file_name()
        imageio.imwrite(os.path.join(config.images_dir(), fn), img)
        self.s.images.append(config.ImageEntry(file=fn, name=name))
        config.save(self.s)
        self._refresh_tree(select=len(self.s.images) - 1)
        self.log(f"'{name}' 을(를) 등록했어요 ({img.shape[1]}×{img.shape[0]}). 설정 창에서 누르는 방식을 정해 주세요.")
        if open_options:
            self.edit_image(len(self.s.images) - 1)   # 등록하면서 옵션을 정하게 한다

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self.root, title="등록할 그림 파일 고르기 (여러 개 가능)",
            filetypes=[("이미지", "*.png *.jpg *.jpeg *.bmp"), ("모든 파일", "*.*")])
        for p in paths:
            try:
                img = imageio.imread(p)
            except Exception:
                logging.exception("그림 파일 읽기 실패")
                message(self.root, APP_TITLE, f"그림 파일을 열지 못했어요: {os.path.basename(p)}", "error")
                continue
            self._add_image(img, os.path.splitext(os.path.basename(p))[0], open_options=len(paths) == 1)

    def image_of(self, e: config.ImageEntry):
        if e.file not in self.cache:
            self.cache[e.file] = imageio.imread(os.path.join(config.images_dir(), e.file))
        return self.cache[e.file]

    def _row(self, e: config.ImageEntry) -> tuple[tuple, tuple]:
        """목록 한 줄의 값과 색 표시."""
        try:
            self.image_of(e)
            name = e.name
        except Exception:
            name = f"{e.name} (파일 없음)"
        values = ("켜짐" if e.enabled else "꺼짐", name, self.act_text(e), f"{round(e.threshold * 100)}%",
                  self.how_text(e), "")
        tags = ("off",) if not e.enabled else ("stop",) if e.action == "stop" else ()
        return values, tags

    def _refresh_tree(self, select: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        for i, e in enumerate(self.s.images):
            values, tags = self._row(e)
            self.tree.insert("", "end", iid=str(i), values=values, tags=tags)
        if select is not None and 0 <= select < len(self.s.images):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))
        self._update_sel_buttons()
        self._update_start_button()

    def selected(self) -> int | None:
        if not getattr(self, "tree", None) or not self.tree.winfo_exists():
            return None
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def on_select(self) -> None:
        self._update_sel_buttons()
        self._show_preview(self.selected())

    def _show_preview(self, i: int | None) -> None:
        if i is None:
            self.preview.configure(image="", text="이미지를 고르면\n여기 보여요")
            self.v_pvinfo.set("골라 주세요")
            return
        e = self.s.images[i]
        try:
            img = self.image_of(e)
            h, w = img.shape[:2]
            scale = min(1.0, 136 / w, 74 / h)
            if scale < 1.0:
                img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            self._preview = to_photo(img)
            self.preview.configure(image=self._preview, text="")
            self.v_pvinfo.set(f"{e.name} · {w}×{h}")
        except Exception:
            self.preview.configure(image="", text="그림 파일 없음")
            self.v_pvinfo.set(e.name)

    @staticmethod
    def how_text(e) -> str:
        """목록의 '누르는 방식' 칸."""
        if e.action == "stop":
            return "누르지 않고 멈춰요"
        if e.fixed_mode == "count":
            return f"찾은 자리를 {e.fixed_clicks}번 이어서"
        if e.fixed_mode == "max":
            return f"찾은 자리를 {e.fixed_seconds:g}초 연타" + ("" if e.fixed_exclusive else " (함께)")
        if e.same_spot_clicks == 0:
            return "보이는 내내 계속"
        return f"보일 때 {e.same_spot_clicks}번"

    def toggle_use(self) -> None:
        i = self.selected()
        if i is None:
            return
        e = self.s.images[i]
        e.enabled = not e.enabled
        config.save(self.s)
        values, tags = self._row(e)
        self.tree.item(str(i), values=values[:-1] + (self.tree.set(str(i), "last"),), tags=tags)
        self._update_sel_buttons()
        self._update_start_button()
        self.log(f"'{e.name}' 을(를) " + ("켰어요" if e.enabled else "잠시 껐어요 (찾지 않아요)"))

    @staticmethod
    def act_text(e) -> str:
        return "멈추기" if e.action == "stop" else "누르기"

    def _replace_image(self, i: int, img) -> None:
        """등록 이미지 i 의 그림만 바꾼다(이름·옵션은 그대로)."""
        e = self.s.images[i]
        old = e.file
        fn = self._new_file_name()
        imageio.imwrite(os.path.join(config.images_dir(), fn), img)
        e.file = fn
        config.save(self.s)
        self.cache.pop(old, None)
        try:
            os.remove(os.path.join(config.images_dir(), old))
        except OSError:
            pass
        self._refresh_tree(select=i)
        self.on_select()
        self.log(f"'{e.name}' 의 그림을 바꿨어요 ({img.shape[1]}×{img.shape[0]})")

    def edit_image(self, index: int | None = None) -> None:
        """등록 이미지의 설정 창: 이름·켜짐·찾았을 때 할 일·닮음 기준·누르는 방식·그림."""
        i = self.selected() if index is None else index
        if i is None or self.runner or not (0 <= i < len(self.s.images)):
            if i is None and not self.runner:
                message(self.root, APP_TITLE, "설정을 바꿀 이미지를 목록에서 먼저 골라 주세요.")
            return
        e = self.s.images[i]
        dlg = dialog_window(self.root, f"이미지 설정 - {e.name}")
        frm = ttk.Frame(dlg, padding=PAD)
        frm.pack(fill="both", expand=True)

        v_name = tk.StringVar(value=e.name)
        v_use = tk.BooleanVar(value=e.enabled)
        v_act = tk.StringVar(value=e.action)
        v_thr = tk.StringVar(value=str(round(e.threshold * 100)))
        v_same = tk.StringVar(value=str(e.same_spot_clicks))
        # 누르는 방식 하나 = fixed_mode (off / count / max)
        v_mode = tk.StringVar(value=e.fixed_mode if e.fixed_mode in ("off", "max") else "count")
        v_fcnt = tk.StringVar(value=str(e.fixed_clicks))
        v_fsec = tk.StringVar(value=f"{e.fixed_seconds:g}")
        v_fexc = tk.BooleanVar(value=e.fixed_exclusive)

        # 위: 기본 + 그림
        basic = card(frm)
        basic.pack(fill="x")
        card_header(basic, "기본")
        head = ttk.Frame(basic)
        head.pack(fill="x", pady=(4, 0))
        pic = ttk.Frame(head)
        pic.pack(side="right", padx=(PAD, 0), anchor="n")
        box = thumbnail_box(pic, 144, 104)
        box.pack()
        try:
            img = self.image_of(e)
            h, w = img.shape[:2]
            scale = min(1.0, 136 / w, 98 / h)
            if scale < 1.0:
                img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            dlg._photo = to_photo(img)
            tk.Label(box, image=dlg._photo, bg=self.pal.bg).pack(fill="both", expand=True)
            ttk.Label(pic, text=f"{w}×{h} 픽셀", style="Sub.TLabel").pack()
        except Exception:
            tk.Label(box, text="그림 파일 없음", bg=self.pal.bg, fg=self.pal.sub).pack(fill="both", expand=True)

        grid = ttk.Frame(head)
        grid.pack(side="left", fill="both", expand=True)
        ttk.Label(grid, text="이름").grid(row=0, column=0, sticky="w", pady=2)
        nf = ttk.Frame(grid)
        nf.grid(row=0, column=1, sticky="w", pady=2)
        ent = ttk.Entry(nf, textvariable=v_name, width=20)
        ent.pack(side="left")
        ttk.Checkbutton(nf, text="이 이미지 찾기 (끄면 쉬어요)", variable=v_use).pack(side="left", padx=(PAD, 0))
        ttk.Label(grid, text="찾았을 때").grid(row=1, column=0, sticky="w", pady=2)
        af = ttk.Frame(grid)
        af.grid(row=1, column=1, sticky="w", pady=2)
        ttk.Radiobutton(af, text="그 자리를 누르기", value="click", variable=v_act).pack(side="left")
        ttk.Radiobutton(af, text="매크로 멈추기 (누르지 않음)", value="stop", variable=v_act).pack(
            side="left", padx=(PAD, 0))
        ttk.Label(grid, text="닮음 기준").grid(row=2, column=0, sticky="w", pady=2, padx=(0, PAD))
        tf = ttk.Frame(grid)
        tf.grid(row=2, column=1, sticky="w", pady=2)
        ttk.Spinbox(tf, from_=30, to=100, increment=1, width=5, textvariable=v_thr).pack(side="left")
        ttk.Label(tf, text="%").pack(side="left", padx=(4, GAP))
        ttk.Label(tf, text="놓치면 낮추고, 엉뚱한 곳을 누르면 올려요", style="Sub.TLabel").pack(side="left")

        # 누르는 방식: 하나만 고르고, 고른 줄의 칸만 켠다
        how = card(frm)
        how.pack(fill="x", pady=(GAP, 0))
        card_header(how, "누르는 방식", hint="하나만 골라요")
        rows = ttk.Frame(how)
        rows.pack(fill="x", pady=(4, 0))
        radios = []

        def choice(row, value, text):
            rb = ttk.Radiobutton(rows, text=text, value=value, variable=v_mode)
            rb.grid(row=row, column=0, sticky="w", padx=(0, PAD), pady=2)
            radios.append(rb)
            f = ttk.Frame(rows)
            f.grid(row=row, column=1, sticky="w", pady=2)
            return f

        f = choice(0, "off", "보일 때 누르기")
        ttk.Label(f, text="같은 자리는").pack(side="left", padx=(0, GAP))
        sp_same = ttk.Spinbox(f, from_=0, to=99, increment=1, width=5, textvariable=v_same)
        sp_same.pack(side="left")
        ttk.Label(f, text="번까지 (0 = 보이는 내내)", style="Sub.TLabel").pack(side="left", padx=(GAP, 0))
        f = choice(1, "count", "찾은 자리를 이어서 누르기")
        sp_fcnt = ttk.Spinbox(f, from_=1, to=999, increment=1, width=5, textvariable=v_fcnt)
        sp_fcnt.pack(side="left")
        ttk.Label(f, text="번").pack(side="left", padx=(GAP, 0))
        f = choice(2, "max", "찾은 자리를 연타하기")
        sp_fsec = ttk.Spinbox(f, from_=0.1, to=600, increment=0.5, width=5, textvariable=v_fsec)
        sp_fsec.pack(side="left")
        ttk.Label(f, text="초 동안").pack(side="left", padx=(GAP, 0))
        xf = ttk.Frame(how)
        xf.pack(fill="x", padx=(28, 0))
        ttk.Label(xf, text="연타하는 동안").pack(side="left", padx=(0, GAP))
        rb1 = ttk.Radiobutton(xf, text="이 자리만 (가장 빠름)", value=True, variable=v_fexc)
        rb1.pack(side="left")
        rb2 = ttk.Radiobutton(xf, text="다른 이미지도 함께", value=False, variable=v_fexc)
        rb2.pack(side="left", padx=(PAD, 0))
        stop_note = ttk.Label(how, text="'매크로 멈추기'로 정한 이미지는 누르지 않으므로 이 칸은 쓰지 않아요.",
                              style="Sub.TLabel")

        def sync(*_):
            click = v_act.get() == "click"
            mode = v_mode.get()
            for w_ in radios:
                w_.configure(state="normal" if click else "disabled")
            sp_same.configure(state="normal" if click and mode == "off" else "disabled")
            sp_fcnt.configure(state="normal" if click and mode == "count" else "disabled")
            for w_ in (sp_fsec, rb1, rb2):
                w_.configure(state="normal" if click and mode == "max" else "disabled")
            if click:
                stop_note.pack_forget()
            else:
                stop_note.pack(anchor="w", pady=(4, 0))
        for var in (v_act, v_mode):
            var.trace_add("write", sync)
        sync()

        # 그림 바꾸기
        rf = card(frm)
        rf.pack(fill="x", pady=(GAP, 0))
        card_header(rf, "그림 바꾸기", hint="설정은 그대로 둬요")
        rrow = ttk.Frame(rf)
        rrow.pack(fill="x", pady=(GAP, 0))

        def collect() -> bool:
            name = v_name.get().strip()

            def fail(text: str) -> bool:
                message(dlg, APP_TITLE, text, "error")
                return False
            try:
                thr = int(float(v_thr.get()))
                same = int(float(v_same.get()))
                fsec = float(v_fsec.get())
                fcnt = int(float(v_fcnt.get()))
            except ValueError:
                return fail("숫자 칸에는 숫자만 넣어 주세요.")
            if not name:
                return fail("이름을 넣어 주세요.")
            if not (30 <= thr <= 100):
                return fail("닮음 기준은 30~100% 사이로 넣어 주세요.")
            if not (0 <= same <= 99):
                return fail("같은 자리 누름 횟수는 0~99번 사이로 넣어 주세요.")
            if not (1 <= fcnt <= 999):
                return fail("이어서 누를 횟수는 1~999번 사이로 넣어 주세요.")
            if not (0.1 <= fsec <= 600):
                return fail("연타할 시간은 0.1~600초 사이로 넣어 주세요.")
            e.name, e.enabled, e.action = name, bool(v_use.get()), v_act.get()
            e.threshold, e.same_spot_clicks = thr / 100, same
            e.fixed_mode = v_mode.get()
            e.fixed_clicks, e.fixed_seconds, e.fixed_exclusive = fcnt, fsec, bool(v_fexc.get())
            config.save(self.s)
            self._refresh_tree(select=i)
            self.on_select()
            return True

        def close():
            dlg.grab_release()
            dlg.destroy()

        def save():
            if collect():
                self.log(f"'{e.name}' 설정을 저장했어요: {'켜짐' if e.enabled else '꺼짐'}, 찾으면 {self.act_text(e)}, "
                         f"닮음 기준 {round(e.threshold * 100)}%, {self.how_text(e)}")
                close()

        def from_file():
            path = filedialog.askopenfilename(parent=dlg, title="새 그림 파일 고르기",
                                              filetypes=[("그림 파일", "*.png *.jpg *.jpeg *.bmp"), ("모든 파일", "*.*")])
            if not path:
                return
            try:
                new = imageio.imread(path)
            except Exception:
                logging.exception("그림 파일 읽기 실패")
                message(dlg, APP_TITLE, f"그림 파일을 열지 못했어요: {os.path.basename(path)}", "error")
                return
            if collect():
                close()
                self._replace_image(i, new)
                self.edit_image(i)

        def from_screen():
            if collect():
                close()
                self.pick_area(f"replace:{i}")

        ttk.Button(rrow, text="화면에서 다시 자르기", command=from_screen).pack(side="left")
        ttk.Button(rrow, text="그림 파일 불러오기", command=from_file).pack(side="left", padx=GAP)
        bf = ttk.Frame(frm)
        bf.pack(fill="x", pady=(PAD, 0))
        ttk.Button(bf, text="취소", command=close).pack(side="right")
        ttk.Button(bf, text="저장", command=save, style="Accent.TButton").pack(side="right", padx=GAP)
        ttk.Label(bf, text="Enter: 저장   Esc: 취소", style="Sub.TLabel").pack(side="left")
        dlg.bind("<Return>", lambda ev: save())
        dlg.bind("<Escape>", lambda ev: close())
        dlg.protocol("WM_DELETE_WINDOW", close)
        self._place_dialog(dlg)
        dlg.grab_set()
        ent.focus_set()

    def delete_image(self) -> None:
        i = self.selected()
        if i is None or self.runner:
            return
        e = self.s.images[i]
        if not message(self.root, APP_TITLE, f"'{e.name}' 을(를) 목록에서 지울까요?\n(지우면 되살릴 수 없어요)", "ask"):
            return
        self.s.images.pop(i)
        self.cache.pop(e.file, None)
        try:
            os.remove(os.path.join(config.images_dir(), e.file))
        except OSError:
            pass
        config.save(self.s)
        self._refresh_tree()
        self._show_preview(None)
        self.log(f"'{e.name}' 을(를) 지웠어요")

    # ------------------------------------------------------------ 설정 값
    def save_form(self, quiet: bool = False, parent=None) -> bool:
        try:
            region = [int(v.get()) for v in self.v_region]
            nums = [int(v.get()) for v in (self.v_interval, self.v_gap, self.v_hold, self.v_move)]
        except ValueError:
            if not quiet:
                message(parent or self.root, APP_TITLE, "범위와 고급 설정 칸에는 숫자만 넣어 주세요.", "error")
            return False
        if any(n < 0 for n in nums) or region[2] <= 0 or region[3] <= 0:
            if not quiet:
                message(parent or self.root, APP_TITLE, "범위의 가로·세로는 1 이상, 고급 설정의 시간은 0 이상이어야 해요.", "error")
            return False
        self.s.region = region
        self.s.interval_ms, self.s.gap_ms, self.s.hold_ms, self.s.move_wait_ms = nums
        self.s.restore_cursor = bool(self.v_restore.get())
        self.s.speed_preset = self.v_preset.get()
        config.apply_preset(self.s)
        self.v_speed_label.set(self._speed_button_text())
        config.save(self.s)
        return True

    def targets(self) -> list[Target]:
        out = []
        for e in self.s.images:
            if not e.enabled:
                continue
            try:
                out.append(Target(e.name, self.image_of(e), e.threshold, e.action, e.same_spot_clicks,
                                  e.fixed_mode, e.fixed_seconds, e.fixed_exclusive, e.fixed_clicks))
            except Exception:
                logging.exception("그림 파일 읽기 실패")
                self.log(f"'{e.name}' 의 그림 파일을 읽지 못해 건너뛰어요.")
        return out

    # ------------------------------------------------------------ 찾아보기 / 시작 / 멈춤
    def test_once(self) -> None:
        if self.runner or not self.save_form():
            return
        targets = [(e, self.image_of(e)) for e in self.s.images if e.enabled]
        if not targets:
            message(self.root, APP_TITLE, "켜진 이미지가 없어요. ② 에서 이미지를 먼저 등록해 주세요.")
            return
        self.root.withdraw()
        self.root.after(300, lambda: self._test_once_run(targets))

    def _test_once_run(self, targets) -> None:
        try:
            with capture.screen_grabber() as sct:
                screen = capture.grab(sct, self.s.region)
            parts = []
            for e, img in targets:
                n = len(matcher.find_all(screen, img, e.threshold))
                best = matcher.best_score(screen, img)
                parts.append(f"{e.name} {n}개 (가장 닮은 곳 {best * 100:.0f}%, 기준 {round(e.threshold * 100)}%)")
            self.log("찾아보기: " + ", ".join(parts))
        except Exception as ex:
            self.log(f"찾아보기를 하지 못했어요: {ex}")
        finally:
            self.root.deiconify()

    def toggle(self) -> None:
        if self.runner:
            self.stop()
        else:
            self.start()

    def start(self) -> None:
        if self.runner or not self.save_form():
            return
        targets = self.targets()
        if not targets:
            message(self.root, APP_TITLE, "켜진 이미지가 없어요. ② 에서 누를 이미지를 먼저 등록해 주세요.")
            return
        rw, rh = self.s.region[2], self.s.region[3]
        for t in targets:
            if t.image.shape[1] > rw or t.image.shape[0] > rh:
                self.log(f"'{t.name}' 이(가) 찾을 범위보다 커서 찾을 수 없어요. 범위를 넓혀 주세요.")
        s = self.s
        self.runner = Runner(s.region, targets, s.interval_ms, s.gap_ms, s.hold_ms, s.move_wait_ms,
                             s.restore_cursor,
                             on_round=lambda r: self.q.put(("round", r)),
                             on_end=lambda r: self.q.put(("end", r)))
        self._update_start_button()
        self._set_status("run", "실행 중이에요 · 멈추려면 F8")
        self.root.title(RUNNING_TITLE)          # 창이 내려가 있어도 작업 표시줄에서 알 수 있게
        self.root.iconphoto(False, self.icon_run)
        self.log(f"시작했어요: 이미지 {len(targets)}개를 범위 {s.region} 에서 찾아요.")
        self.root.iconify()          # 매크로가 이 창을 누르지 않게 내려 둔다
        runner = self.runner
        t0 = time.monotonic()

        # 창이 다 내려간 뒤(내려가는 동작이 끝나도록 조금 더 기다려) 살피기 시작한다.
        # 첫 바퀴에 이 창이 찍혀 그 밑의 것을 놓치거나 이 창을 누르지 않게 하려는 것.
        def begin():
            if self.runner is not runner or runner.stop_event.is_set():
                self._on_end(runner)
                return
            if self.root.state() != "iconic" and time.monotonic() - t0 < 2.0:
                self.root.after(50, begin)
                return
            self.root.after(400, lambda: runner.start() if self.runner is runner
                            and not runner.stop_event.is_set() else self._on_end(runner))
        self.root.after(50, begin)

    def stop(self) -> None:
        if self.runner:
            self.runner.stop()

    def poll(self) -> None:
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "toggle":
                    self.toggle()
                elif kind == "round":
                    self._on_round(data)
                elif kind == "end":
                    self._on_end(data)
        except queue.Empty:
            pass
        self.root.after(30, self.poll)

    def _on_round(self, r) -> None:
        self._set_status("run", f"실행 중 · {r.round_no}번째 살핌 · 찾음 {r.found} / 누름 {r.clicked}")
        for i, e in enumerate(self.s.images):
            if e.enabled and self.tree.exists(str(i)):
                self.tree.set(str(i), "last", str(r.names.get(e.name, 0)))
        if r.clicked:
            self.log(f"{r.round_no}번째 살핌: {r.found}개 찾아 {r.clicked}번 눌렀어요")

    def _on_end(self, runner) -> None:
        if runner is not self.runner:
            return
        self.runner = None
        self._update_start_button()
        self.root.title(self.title)
        self.root.iconphoto(False, self.icon_idle)
        if runner.error:
            self._set_status("error", f"오류로 멈췄어요: {runner.error}")
            self.log(f"오류로 멈췄어요: {runner.error}")
        elif runner.stop_reason:
            self._set_status("stop", f"'{runner.stop_reason}' 이(가) 보여서 멈췄어요")
            self.log(f"'{runner.stop_reason}' 이(가) 보여서 매크로를 멈췄어요.")
        else:
            self._set_status("idle", "멈춰 있어요")
            self.log("멈췄어요.")
        self.root.deiconify()
        self.root.lift()

    def on_close(self) -> None:
        if self.runner:
            self.runner.stop()
            if self.runner.thread.is_alive():
                self.runner.thread.join(2)
        self.save_form(quiet=True)
        self.hotkey.stop()
        self.root.destroy()


def main() -> None:
    capture.set_dpi_aware()
    config.setup_logging()
    logging.info("시작 v%s", VERSION)
    root = tk.Tk()
    app = App(root)
    root.update_idletasks()
    # 목록 열이 잘리는 너비까지는 줄지 않게
    root.minsize(max(720, min(root.winfo_reqwidth(), root.winfo_screenwidth() - 16)), 540)
    root.after(100, app.fit_to_screen)
    root.mainloop()
