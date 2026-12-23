"""화면: ① 찾을 범위 ② 누를 이미지 ③ 시작/멈춤(F8), 고급 설정, 진행 기록."""
from __future__ import annotations

import base64
import logging
import os
import queue
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import cv2

from . import config, core
from .hotkey import VK_F8, GlobalHotkey
from .runner import Runner, Target

APP_TITLE = "이미지 클릭 매크로"
VERSION = "0.2.2"
FONT = ("맑은 고딕", 9)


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


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.s = config.load()
        if self.s.region[2] <= 0 or self.s.region[3] <= 0:
            self.s.region = list(core.virtual_screen())
        self.runner: Runner | None = None
        self.q: queue.Queue = queue.Queue()
        self.cache: dict[str, object] = {}     # 파일 이름 -> 이미지 배열
        self._loading_thr = False
        self._preview = None
        self._ov_img = None

        root.title(f"{APP_TITLE} v{VERSION}")
        root.option_add("*Font", FONT)
        style = ttk.Style()
        style.configure(".", font=FONT)
        style.configure("Big.TButton", font=("맑은 고딕", 12, "bold"), padding=8)
        style.configure("Accent.TButton", font=("맑은 고딕", 9, "bold"))
        style.configure("Hint.TLabel", foreground="#6b6b6b")
        style.configure("Status.TLabel", font=("맑은 고딕", 10, "bold"))
        self._build()
        self._refresh_tree()

        self.hotkey = GlobalHotkey(VK_F8, lambda: self.q.put(("toggle", None)))
        if not self.hotkey.start():
            self.log("F8 키를 쓸 수 없습니다(다른 프로그램이 쓰는 중). '시작' 버튼으로 시작/멈춤 하세요.")
        else:
            self.log("준비됐습니다. ① 범위를 정하고 ② 누를 이미지를 등록한 뒤 ③ 시작(F8)을 누르세요.")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(50, self.poll)

    # ------------------------------------------------------------ 화면 구성
    def _build(self) -> None:
        pad = {"padx": 6, "pady": 3}
        main = ttk.Frame(self.root, padding=6)
        main.pack(fill="both", expand=True)

        # ① 범위
        f1 = ttk.LabelFrame(main, text=" ① 어디에서 찾을까요?  (찾을 화면 범위) ", padding=6)
        f1.pack(fill="x", **pad)
        r1 = ttk.Frame(f1)
        r1.pack(fill="x")
        b = ttk.Button(r1, text="마우스로 범위 그리기", command=lambda: self.pick_area("region"))
        b.pack(side="left", padx=(0, 4))
        Tip(b, "화면이 잠시 멈춘 사진으로 바뀝니다. 찾을 곳을 마우스로 끌어 네모를 그리세요.")
        b = ttk.Button(r1, text="모니터 전체", command=self.full_screen)
        b.pack(side="left", padx=4)
        Tip(b, "모니터 화면 전체에서 찾습니다. 범위가 넓을수록 조금 느려집니다.")
        ttk.Label(r1, text="이 범위 안에서만 찾습니다.", style="Hint.TLabel").pack(side="left", padx=8)
        r2 = ttk.Frame(f1)
        r2.pack(fill="x", pady=(4, 0))
        self.v_region = [tk.StringVar(value=str(v)) for v in self.s.region]
        for i, lab in enumerate(["왼쪽 X", "위쪽 Y", "가로", "세로"]):
            ttk.Label(r2, text=lab).pack(side="left", padx=(0 if i == 0 else 8, 2))
            ttk.Entry(r2, textvariable=self.v_region[i], width=6).pack(side="left")
        ttk.Label(r2, text="(픽셀)", style="Hint.TLabel").pack(side="left", padx=6)

        # ② 이미지
        f2 = ttk.LabelFrame(main, text=" ② 무엇을 찾아서 누를까요?  (등록한 이미지) ", padding=6)
        f2.pack(fill="both", expand=True, **pad)
        b1 = ttk.Frame(f2)
        b1.pack(fill="x")
        b = ttk.Button(b1, text="＋ 화면에서 잘라 등록", command=lambda: self.pick_area("crop"))
        b.pack(side="left", padx=(0, 4))
        Tip(b, "지금 화면에서 누를 대상을 마우스로 끌어 네모로 잘라 등록합니다.")
        b = ttk.Button(b1, text="＋ 이미지 파일 불러오기", command=self.add_files)
        b.pack(side="left", padx=4)
        Tip(b, "PNG·JPG 같은 그림 파일을 골라 등록합니다. 여러 개를 한꺼번에 골라도 됩니다.")
        ttk.Label(b1, text="보이면 왼쪽 위부터 차례로 누릅니다. 줄을 두 번 누르면 설정 창.",
                  style="Hint.TLabel").pack(side="left", padx=8)
        top = ttk.Frame(f2)
        top.pack(fill="both", expand=True, pady=(4, 0))
        cols = ("use", "name", "act", "thr", "how", "last")
        self.tree = ttk.Treeview(top, columns=cols, show="headings", height=5, selectmode="browse")
        for c, t, w in zip(cols, ["켜짐", "이름", "찾으면", "닮음 기준", "누르는 방식", "찾은 수"],
                           [40, 100, 56, 72, 140, 56]):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c in ("name", "how") else "center",
                             stretch=c in ("name", "how"))
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        self.tree.bind("<Double-1>", lambda e: self.edit_image())
        pv = ttk.Frame(top, width=140)
        pv.pack(side="left", fill="y", padx=(8, 0))
        pv.pack_propagate(False)      # 그림 크기에 따라 창이 늘었다 줄었다 하지 않게
        box = tk.Frame(pv, width=136, height=100, relief="sunken", bd=1, bg="#f4f4f4")
        box.pack()
        box.pack_propagate(False)
        self.preview = tk.Label(box, text="이미지를 고르면\n여기 보입니다", bg="#f4f4f4", fg="#888")
        self.preview.pack(fill="both", expand=True)
        self.v_pvinfo = tk.StringVar(value="")
        ttk.Label(pv, textvariable=self.v_pvinfo, style="Hint.TLabel", justify="center").pack(pady=(2, 0))

        b2 = ttk.Frame(f2)
        b2.pack(fill="x", pady=(4, 0))
        ttk.Label(b2, text="고른 이미지:").pack(side="left", padx=(0, 4))
        self.sel_buttons = []
        for text, cmd, tip in [
                ("설정 바꾸기", self.edit_image, "이름, 찾았을 때 할 일, 닮음 기준, 누르는 방식, 그림을 바꿉니다."),
                ("켜기/끄기", self.toggle_use, "끄면 지우지 않고 잠시 쉬게 합니다(찾지 않음)."),
                ("삭제", self.delete_image, "목록에서 지웁니다.")]:
            b = ttk.Button(b2, text=text, command=cmd)
            b.pack(side="left", padx=2)
            Tip(b, tip)
            self.sel_buttons.append(b)
        b = ttk.Button(b2, text="찾아보기 (누르지 않음)", command=self.test_once)
        b.pack(side="right")
        Tip(b, "켜진 이미지가 지금 범위 안에 몇 개 보이는지, 얼마나 닮았는지만 알려 줍니다. "
               "닮음 기준을 정할 때 쓰세요.")

        # ③ 시작
        f3 = ttk.LabelFrame(main, text=" ③ 시작하기 ", padding=6)
        f3.pack(fill="x", **pad)
        self.btn = ttk.Button(f3, text="▶  시작  (F8)", style="Big.TButton", command=self.toggle, width=16)
        self.btn.pack(side="left")
        sf = ttk.Frame(f3)
        sf.pack(side="left", padx=12, fill="x", expand=True)
        self.v_status = tk.StringVar(value="멈춰 있음")
        ttk.Label(sf, textvariable=self.v_status, style="Status.TLabel").pack(anchor="w")
        ttk.Label(sf, text="F8 키로 언제든 시작·멈춤. 시작하면 이 창은 작업 표시줄로 내려갑니다.",
                  style="Hint.TLabel").pack(anchor="w")

        # 고급 설정은 따로 작은 창(처음 쓰는 사람은 몰라도 되는 값)
        self.v_interval = tk.StringVar(value=str(self.s.interval_ms))
        self.v_gap = tk.StringVar(value=str(self.s.gap_ms))
        self.v_hold = tk.StringVar(value=str(self.s.hold_ms))
        self.v_move = tk.StringVar(value=str(self.s.move_wait_ms))
        self.v_restore = tk.BooleanVar(value=self.s.restore_cursor)
        self.v_preset = tk.StringVar(value=self.s.speed_preset)
        rb = ttk.Frame(f3)
        rb.pack(side="right", anchor="n")
        b = ttk.Button(rb, text="고급 설정…", command=self.open_advanced)
        b.pack(anchor="e")
        self.v_speed_label = tk.StringVar(value=self._speed_label())
        ttk.Label(rb, textvariable=self.v_speed_label, style="Hint.TLabel").pack(anchor="e", pady=(2, 0))
        Tip(b, "누르는 속도와 마우스 동작을 바꿉니다. 보통은 그대로 두면 됩니다.")

        # 기록
        self.f_log = ttk.LabelFrame(main, text=" 진행 기록 ", padding=3)
        self.f_log.pack(fill="both", expand=True, **pad)
        self.logbox = tk.Text(self.f_log, height=4, state="disabled", wrap="none", bg="#fafafa", relief="flat")
        self.logbox.pack(fill="both", expand=True)
        self._update_sel_buttons()

    SPEED_NAMES = {"custom": "직접 입력", "light": "가벼움", "balanced": "균형", "fast": "빠름", "veryfast": "매우 빠름"}

    def _speed_label(self) -> str:
        return f"속도: {self.SPEED_NAMES.get(self.s.speed_preset, '직접 입력')}"

    def open_advanced(self) -> None:
        if self.runner:
            return
        dlg = tk.Toplevel(self.root)
        dlg.title("고급 설정 - 누르는 속도")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        frm = ttk.Frame(dlg, padding=10)
        frm.pack(fill="both", expand=True)
        old = [v.get() for v in (self.v_interval, self.v_gap, self.v_hold, self.v_move)] + [self.v_restore.get()]
        old_preset = self.v_preset.get()
        # 세팅 고르기
        pf = ttk.LabelFrame(frm, text=" 세팅 고르기 ", padding=6)
        pf.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 8))
        presets = [("custom", "직접 입력", "아래 값을 내가 정합니다."),
                   ("light", "가벼움", "컴퓨터를 가장 적게 씁니다. 1초에 약 6번 살핌, 알아채기 평균 0.1초(최대 약 0.2초)"),
                   ("balanced", "균형", "반응과 컴퓨터 사용의 균형. 1초에 약 19번 살핌, 평균 0.04초(최대 약 0.06초)"),
                   ("fast", "빠름", "쉬지 않고 살핍니다. 1초에 약 58번, 평균 0.02초. 컴퓨터를 많이 씁니다"),
                   ("veryfast", "매우 빠름", "빠름 + 누르기 사이 쉼 없음. 같은 시간에 약 36% 더 누릅니다. 컴퓨터를 가장 많이 씁니다")]
        for r, (key, name, desc) in enumerate(presets):
            ttk.Radiobutton(pf, text=name, value=key, variable=self.v_preset).grid(row=r, column=0, sticky="w", pady=1)
            ttk.Label(pf, text=desc, style="Hint.TLabel").grid(row=r, column=1, sticky="w", padx=(8, 0))
        entries = []
        items = [("화면을 다시 살피는 간격", self.v_interval, "한 바퀴 다 누른 뒤 다음에 화면을 볼 때까지"),
                 ("누르기와 누르기 사이", self.v_gap, "한 곳을 누르고 다음 곳을 누르기까지"),
                 ("버튼을 누르고 있는 시간", self.v_hold, "눌렀다 떼기까지. 클릭이 씹히면 늘리세요"),
                 ("마우스를 옮긴 뒤 기다림", self.v_move, "마우스를 옮기고 누르기 전까지")]
        for r, (lab, var, hint) in enumerate(items, start=1):
            ttk.Label(frm, text=lab).grid(row=r, column=0, sticky="e", pady=3)
            en = ttk.Entry(frm, textvariable=var, width=6)
            en.grid(row=r, column=1, padx=(6, 2), pady=3)
            entries.append(en)
            ttk.Label(frm, text="ms").grid(row=r, column=2, sticky="w")
            ttk.Label(frm, text=hint, style="Hint.TLabel").grid(row=r, column=3, sticky="w", padx=(8, 0))
        ttk.Checkbutton(frm, text="누른 뒤 마우스를 원래 자리로 돌려놓기", variable=self.v_restore).grid(
            row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Label(frm, text="1000ms = 1초. 숫자가 작을수록 빨리 누르지만 컴퓨터를 더 씁니다. "
                            "고정 세팅을 고르면 값이 채워지고 잠깁니다.", style="Hint.TLabel").grid(
            row=6, column=0, columnspan=4, sticky="w", pady=(2, 0))
        bf = ttk.Frame(frm)
        bf.grid(row=7, column=0, columnspan=4, sticky="e", pady=(10, 0))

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
            if self.save_form():
                self.log(f"고급 설정 저장: {self._speed_label()} (살피는 간격 {self.s.interval_ms}, 사이 {self.s.gap_ms}, "
                         f"누름 {self.s.hold_ms}, 옮긴 뒤 {self.s.move_wait_ms} ms)")
                close()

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

        def close():
            self.v_preset.trace_remove("write", trace_id)
            dlg.grab_release()
            dlg.destroy()

        ttk.Button(bf, text="처음 값으로", command=defaults).pack(side="left", padx=(0, 20))
        ttk.Button(bf, text="저장", command=ok, style="Accent.TButton").pack(side="left", padx=2)
        ttk.Button(bf, text="취소", command=cancel).pack(side="left", padx=2)
        dlg.bind("<Return>", lambda e: ok())
        dlg.bind("<Escape>", lambda e: cancel())
        dlg.protocol("WM_DELETE_WINDOW", cancel)
        dlg.geometry(f"+{self.root.winfo_rootx() + 40}+{self.root.winfo_rooty() + 120}")
        dlg.grab_set()

    def _update_sel_buttons(self) -> None:
        st = "normal" if self.selected() is not None else "disabled"
        for b in self.sel_buttons:
            b.configure(state=st)

    # ------------------------------------------------------------ 기록
    def log(self, msg: str) -> None:
        logging.info(msg)
        self.logbox.configure(state="normal")
        self.logbox.insert("end", time.strftime("%H:%M:%S ") + msg + "\n")
        lines = int(self.logbox.index("end-1c").split(".")[0])
        if lines > 200:
            self.logbox.delete("1.0", f"{lines - 200}.0")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    # ------------------------------------------------------------ 영역
    def full_screen(self) -> None:
        for var, v in zip(self.v_region, core.virtual_screen()):
            var.set(str(v))
        self.save_form(quiet=True)

    def pick_area(self, purpose: str) -> None:
        if self.runner:
            return
        self.root.withdraw()
        self.root.after(300, lambda: self._open_overlay(purpose))

    def _open_overlay(self, purpose: str) -> None:
        vx, vy, vw, vh = core.virtual_screen()
        try:
            with core.screen_grabber() as sct:
                shot = core.grab(sct, (vx, vy, vw, vh))
        except Exception as e:
            self.root.deiconify()
            messagebox.showerror(APP_TITLE, f"화면을 찍지 못했습니다: {e}")
            return
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.geometry(f"{vw}x{vh}{vx:+d}{vy:+d}")
        top.attributes("-topmost", True)
        cv = tk.Canvas(top, width=vw, height=vh, highlightthickness=0, cursor="crosshair")
        cv.pack()
        self._ov_img = to_photo(shot)
        cv.create_image(0, 0, anchor="nw", image=self._ov_img)
        msg = "찾을 범위를 마우스로 끌어 네모로 그리세요" if purpose == "region" else "등록할 대상을 마우스로 끌어 네모로 감싸세요"
        tid = cv.create_text(vw // 2, 24, text=msg + "   (Esc: 취소)", fill="yellow",
                             font=("맑은 고딕", 12, "bold"))
        bb = cv.bbox(tid)
        cv.tag_lower(cv.create_rectangle(bb[0] - 8, bb[1] - 4, bb[2] + 8, bb[3] + 4, fill="black", outline=""), tid)
        state = {"x0": 0, "y0": 0, "rect": None}

        def press(e):
            state["x0"], state["y0"] = e.x, e.y
            if state["rect"]:
                cv.delete(state["rect"])
            state["rect"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2)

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
            self.log(f"찾을 범위를 정했습니다: 왼쪽 {vx + x0}, 위쪽 {vy + y0}, {x1 - x0}×{y1 - y0}")
        elif purpose.startswith("replace:"):
            i = int(purpose.split(":", 1)[1])
            if 0 <= i < len(self.s.images):
                self._replace_image(i, shot[y0:y1, x0:x1].copy())
                self.edit_image(i)
        else:
            crop = shot[y0:y1, x0:x1].copy()
            default = f"이미지 {len(self.s.images) + 1}"
            name = simpledialog.askstring(APP_TITLE, "이 이미지의 이름을 정해 주세요 (예: 확인 버튼):",
                                         initialvalue=default, parent=self.root)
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
        core.imwrite(os.path.join(config.images_dir(), fn), img)
        self.s.images.append(config.ImageEntry(file=fn, name=name))
        config.save(self.s)
        self._refresh_tree(select=len(self.s.images) - 1)
        self.log(f"'{name}' 을(를) 등록했습니다 ({img.shape[1]}×{img.shape[0]}). 설정 창에서 누르는 방식을 정하세요.")
        if open_options:
            self.edit_image(len(self.s.images) - 1)   # 등록하면서 옵션을 정하게 한다

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self.root, title="등록할 그림 파일 고르기 (여러 개 가능)",
            filetypes=[("이미지", "*.png *.jpg *.jpeg *.bmp"), ("모든 파일", "*.*")])
        for p in paths:
            try:
                img = core.imread(p)
            except Exception as e:
                messagebox.showerror(APP_TITLE, str(e))
                continue
            self._add_image(img, os.path.splitext(os.path.basename(p))[0], open_options=len(paths) == 1)

    def image_of(self, e: config.ImageEntry):
        if e.file not in self.cache:
            self.cache[e.file] = core.imread(os.path.join(config.images_dir(), e.file))
        return self.cache[e.file]

    def _refresh_tree(self, select: int | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        for i, e in enumerate(self.s.images):
            try:
                img = self.image_of(e)
                size = f"{img.shape[1]}×{img.shape[0]}"
            except Exception:
                size = "파일 없음"
            self.tree.insert("", "end", iid=str(i),
                             values=("✔" if e.enabled else "꺼짐", e.name if size != "파일 없음" else f"{e.name} (파일 없음)",
                                     self.act_text(e), f"{round(e.threshold * 100)}%", self.how_text(e), ""))
        if select is not None and 0 <= select < len(self.s.images):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))
        self._update_sel_buttons()

    def selected(self) -> int | None:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def on_select(self) -> None:
        self._update_sel_buttons()
        i = self.selected()
        if i is None:
            return
        e = self.s.images[i]
        try:
            img = self.image_of(e)
            h, w = img.shape[:2]
            scale = min(1.0, 130 / w, 94 / h)
            if scale < 1.0:
                img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            self._preview = to_photo(img)
            self.preview.configure(image=self._preview, text="")
            self.v_pvinfo.set(f"{w}×{h} 픽셀")
        except Exception:
            self.preview.configure(image="", text="그림 파일 없음")
            self.v_pvinfo.set(e.name)

    @staticmethod
    def fixed_text(e) -> str:
        if e.fixed_mode == "count":
            return f"{e.fixed_clicks}번"
        if e.fixed_mode == "max":
            return f"연타 {e.fixed_seconds:g}초 {'단독' if e.fixed_exclusive else '함께'}"
        return "-"

    @staticmethod
    def same_text(e) -> str:
        return "보이는 내내" if e.same_spot_clicks == 0 else f"{e.same_spot_clicks}번"

    @classmethod
    def how_text(cls, e) -> str:
        """목록의 '누르는 방식' 칸."""
        if e.action == "stop":
            return "누르지 않음"
        if e.fixed_mode == "count":
            return f"고정 자리 {e.fixed_clicks}번"
        if e.fixed_mode == "max":
            return f"고정 자리 {e.fixed_seconds:g}초 연타" + ("" if e.fixed_exclusive else " (함께)")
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
        self.tree.set(str(i), "use", "✔" if e.enabled else "꺼짐")
        self.log(f"'{e.name}' {'켬' if e.enabled else '끔(찾지 않음)'}")

    @staticmethod
    def act_text(e) -> str:
        return "멈추기" if e.action == "stop" else "누르기"

    def _replace_image(self, i: int, img) -> None:
        """등록 이미지 i 의 그림만 바꾼다(이름·옵션은 그대로)."""
        e = self.s.images[i]
        old = e.file
        fn = self._new_file_name()
        core.imwrite(os.path.join(config.images_dir(), fn), img)
        e.file = fn
        config.save(self.s)
        self.cache.pop(old, None)
        try:
            os.remove(os.path.join(config.images_dir(), old))
        except OSError:
            pass
        self._refresh_tree(select=i)
        self.on_select()
        self.log(f"'{e.name}' 의 그림을 바꿨습니다 ({img.shape[1]}×{img.shape[0]})")

    def edit_image(self, index: int | None = None) -> None:
        """등록 이미지의 설정 창: 이름·켜짐·찾았을 때 할 일·닮음 기준·누르는 방식·그림."""
        i = self.selected() if index is None else index
        if i is None or self.runner or not (0 <= i < len(self.s.images)):
            if i is None and not self.runner:
                messagebox.showinfo(APP_TITLE, "설정을 바꿀 이미지를 목록에서 먼저 고르세요.")
            return
        e = self.s.images[i]
        dlg = tk.Toplevel(self.root)
        dlg.title(f"이미지 설정 - {e.name}")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        frm = ttk.Frame(dlg, padding=10)
        frm.pack(fill="both", expand=True)

        v_name = tk.StringVar(value=e.name)
        v_use = tk.BooleanVar(value=e.enabled)
        v_act = tk.StringVar(value=e.action)
        v_thr = tk.StringVar(value=str(round(e.threshold * 100)))
        v_same = tk.StringVar(value=str(e.same_spot_clicks))
        v_fon = tk.BooleanVar(value=e.fixed_mode != "off")
        v_fmax = tk.BooleanVar(value=e.fixed_mode == "max")
        v_fcnt = tk.StringVar(value=str(e.fixed_clicks))
        v_fsec = tk.StringVar(value=f"{e.fixed_seconds:g}")
        v_fexc = tk.BooleanVar(value=e.fixed_exclusive)

        # 위: 그림 + 기본
        head = ttk.Frame(frm)
        head.pack(fill="x")
        pic = ttk.Frame(head)
        pic.pack(side="right", padx=(12, 0), anchor="n")
        try:
            img = self.image_of(e)
            h, w = img.shape[:2]
            scale = min(1.0, 130 / max(w, h))
            if scale < 1.0:
                img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            dlg._photo = to_photo(img)
            ttk.Label(pic, image=dlg._photo, relief="sunken").pack()
            ttk.Label(pic, text=f"{w}×{h} 픽셀", style="Hint.TLabel").pack()
        except Exception:
            ttk.Label(pic, text="그림 파일 없음").pack()

        basic = ttk.LabelFrame(head, text=" 기본 ", padding=6)
        basic.pack(side="left", fill="both", expand=True)
        ttk.Label(basic, text="이름").grid(row=0, column=0, sticky="e", pady=3)
        ent = ttk.Entry(basic, textvariable=v_name, width=24)
        ent.grid(row=0, column=1, sticky="w", pady=3)
        ttk.Checkbutton(basic, text="이 이미지 찾기 (끄면 쉬게 함)", variable=v_use).grid(
            row=1, column=1, sticky="w", pady=3)
        ttk.Label(basic, text="찾았을 때").grid(row=2, column=0, sticky="e", pady=3)
        af = ttk.Frame(basic)
        af.grid(row=2, column=1, sticky="w", pady=3)
        ttk.Radiobutton(af, text="그 자리를 누르기", value="click", variable=v_act).pack(side="left")
        ttk.Radiobutton(af, text="매크로 멈추기 (누르지 않음)", value="stop", variable=v_act).pack(side="left", padx=(10, 0))
        ttk.Label(basic, text="닮음 기준").grid(row=3, column=0, sticky="e", pady=3)
        tf = ttk.Frame(basic)
        tf.grid(row=3, column=1, sticky="w", pady=3)
        ttk.Spinbox(tf, from_=30, to=100, increment=1, width=5, textvariable=v_thr).pack(side="left")
        ttk.Label(tf, text="%").pack(side="left", padx=(2, 6))
        ttk.Label(tf, text="놓치면 낮추고, 엉뚱한 곳을 누르면 올리세요", style="Hint.TLabel").pack(side="left")

        # 누르는 방식
        how = ttk.LabelFrame(frm, text=" 누르는 방식 ", padding=6)
        how.pack(fill="x", pady=(8, 0))
        ttk.Label(how, text="같은 자리 반복 누름").grid(row=0, column=0, sticky="e", pady=3)
        sf = ttk.Frame(how)
        sf.grid(row=0, column=1, sticky="w", pady=3)
        sp_same = ttk.Spinbox(sf, from_=0, to=99, increment=1, width=5, textvariable=v_same)
        sp_same.pack(side="left")
        ttk.Label(sf, text="번까지  (한 자리에 계속 보이는 동안, 0 = 보이는 내내)",
                  style="Hint.TLabel").pack(side="left", padx=(4, 0))
        ttk.Separator(how).grid(row=1, column=0, columnspan=2, sticky="ew", pady=4)
        ttk.Label(how, text="찾은 자리 고정해서 누르기").grid(row=2, column=0, sticky="e", pady=3)
        ff = ttk.Frame(how)
        ff.grid(row=2, column=1, sticky="w", pady=3)
        rb_off = ttk.Radiobutton(ff, text="사용 안 함", value=False, variable=v_fon)
        rb_off.pack(side="left")
        rb_on = ttk.Radiobutton(ff, text="사용함", value=True, variable=v_fon)
        rb_on.pack(side="left", padx=(10, 0))
        ttk.Label(ff, text="찾은 자리를 정한 만큼 누름 (위 반복 누름 대신)", style="Hint.TLabel").pack(side="left", padx=(10, 0))
        ttk.Label(how, text="누를 횟수").grid(row=4, column=0, sticky="e", pady=3)
        cf = ttk.Frame(how)
        cf.grid(row=4, column=1, sticky="w", pady=3)
        sp_fcnt = ttk.Spinbox(cf, from_=1, to=999, increment=1, width=5, textvariable=v_fcnt)
        sp_fcnt.pack(side="left")
        ttk.Label(cf, text="번").pack(side="left", padx=(3, 12))
        cb_fmax = ttk.Checkbutton(cf, text="최대한 많이 (정한 시간 동안 연타)", variable=v_fmax)
        cb_fmax.pack(side="left")
        ttk.Label(how, text="연타할 시간").grid(row=5, column=0, sticky="e", pady=3)
        mf = ttk.Frame(how)
        mf.grid(row=5, column=1, sticky="w", pady=3)
        sp_fsec = ttk.Spinbox(mf, from_=0.5, to=600, increment=0.5, width=5, textvariable=v_fsec)
        sp_fsec.pack(side="left")
        ttk.Label(mf, text="초").pack(side="left", padx=(3, 0))
        ttk.Label(how, text="연타하는 동안").grid(row=6, column=0, sticky="e", pady=3)
        xf = ttk.Frame(how)
        xf.grid(row=6, column=1, sticky="w", pady=3)
        rb1 = ttk.Radiobutton(xf, text="이 자리만 누르기 (가장 빠름)", value=True, variable=v_fexc)
        rb1.pack(side="left")
        rb2 = ttk.Radiobutton(xf, text="다른 이미지도 함께 누르기", value=False, variable=v_fexc)
        rb2.pack(side="left", padx=(10, 0))
        stop_note = ttk.Label(how, text="'매크로 멈추기'로 정한 이미지는 누르지 않으므로 이 칸은 쓰지 않습니다.",
                              style="Hint.TLabel")

        def sync(*_):
            click = v_act.get() == "click"
            on, mx = bool(v_fon.get()), bool(v_fmax.get())
            for w_ in (rb_off, rb_on):
                w_.configure(state="normal" if click else "disabled")
            sp_same.configure(state="normal" if click and not on else "disabled")
            cb_fmax.configure(state="normal" if click and on else "disabled")
            sp_fcnt.configure(state="normal" if click and on and not mx else "disabled")
            for w_ in (sp_fsec, rb1, rb2):
                w_.configure(state="normal" if click and on and mx else "disabled")
            if click:
                stop_note.grid_remove()
            else:
                stop_note.grid(row=7, column=0, columnspan=2, sticky="w", pady=(4, 0))
        for var in (v_act, v_fon, v_fmax):
            var.trace_add("write", sync)
        sync()

        # 그림 바꾸기
        rf = ttk.LabelFrame(frm, text=" 그림 바꾸기 (설정은 그대로) ", padding=6)
        rf.pack(fill="x", pady=(8, 0))

        def collect() -> bool:
            name = v_name.get().strip()
            try:
                thr = int(float(v_thr.get()))
                same = int(float(v_same.get()))
                fsec = float(v_fsec.get())
                fcnt = int(float(v_fcnt.get()))
            except ValueError:
                messagebox.showerror(APP_TITLE, "숫자 칸에는 숫자만 넣어 주세요.", parent=dlg)
                return False
            if not name:
                messagebox.showerror(APP_TITLE, "이름을 넣어 주세요.", parent=dlg)
                return False
            if not (30 <= thr <= 100):
                messagebox.showerror(APP_TITLE, "닮음 기준은 30~100% 사이로 넣어 주세요.", parent=dlg)
                return False
            if not (0 <= same <= 99):
                messagebox.showerror(APP_TITLE, "같은 자리 반복 누름은 0~99번 사이로 넣어 주세요.", parent=dlg)
                return False
            if not (1 <= fcnt <= 999):
                messagebox.showerror(APP_TITLE, "누를 횟수는 1~999번 사이로 넣어 주세요.", parent=dlg)
                return False
            if not (0.1 <= fsec <= 600):
                messagebox.showerror(APP_TITLE, "연타할 시간은 0.1~600초 사이로 넣어 주세요.", parent=dlg)
                return False
            e.name, e.enabled, e.action = name, bool(v_use.get()), v_act.get()
            e.threshold, e.same_spot_clicks = thr / 100, same
            e.fixed_mode = ("max" if v_fmax.get() else "count") if v_fon.get() else "off"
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
                self.log(f"'{e.name}' 설정 저장: {'켜짐' if e.enabled else '꺼짐'}, 찾으면 {self.act_text(e)}, "
                         f"닮음 기준 {round(e.threshold * 100)}%, {self.how_text(e)}")
                close()

        def from_file():
            path = filedialog.askopenfilename(parent=dlg, title="새 그림 파일 고르기",
                                              filetypes=[("그림 파일", "*.png *.jpg *.jpeg *.bmp"), ("모든 파일", "*.*")])
            if not path:
                return
            try:
                new = core.imread(path)
            except Exception as ex:
                messagebox.showerror(APP_TITLE, str(ex), parent=dlg)
                return
            if collect():
                close()
                self._replace_image(i, new)
                self.edit_image(i)

        def from_screen():
            if collect():
                close()
                self.pick_area(f"replace:{i}")

        ttk.Button(rf, text="화면에서 다시 자르기", command=from_screen).pack(side="left", padx=(0, 4))
        ttk.Button(rf, text="그림 파일 불러오기", command=from_file).pack(side="left", padx=4)
        bf = ttk.Frame(frm)
        bf.pack(fill="x", pady=(10, 0))
        ttk.Button(bf, text="취소", command=close).pack(side="right", padx=2)
        ttk.Button(bf, text="저장", command=save, style="Accent.TButton").pack(side="right", padx=2)
        ttk.Label(bf, text="Enter: 저장   Esc: 취소", style="Hint.TLabel").pack(side="left")
        dlg.bind("<Return>", lambda ev: save())
        dlg.bind("<Escape>", lambda ev: close())
        dlg.protocol("WM_DELETE_WINDOW", close)
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + 30
        y = max(0, min(self.root.winfo_rooty() + 20, dlg.winfo_screenheight() - dlg.winfo_reqheight() - 80))
        dlg.geometry(f"+{x}+{y}")
        dlg.grab_set()
        ent.focus_set()

    def delete_image(self) -> None:
        i = self.selected()
        if i is None or self.runner:
            return
        e = self.s.images[i]
        if not messagebox.askyesno(APP_TITLE, f"'{e.name}' 을(를) 목록에서 지울까요?\n(지우면 되살릴 수 없습니다)"):
            return
        self.s.images.pop(i)
        self.cache.pop(e.file, None)
        try:
            os.remove(os.path.join(config.images_dir(), e.file))
        except OSError:
            pass
        config.save(self.s)
        self.preview.configure(image="", text="이미지를 고르면\n여기 보입니다")
        self.v_pvinfo.set("")
        self._refresh_tree()
        self.log(f"'{e.name}' 삭제")

    # ------------------------------------------------------------ 설정 값
    def save_form(self, quiet: bool = False) -> bool:
        try:
            region = [int(v.get()) for v in self.v_region]
            nums = [int(v.get()) for v in (self.v_interval, self.v_gap, self.v_hold, self.v_move)]
        except ValueError:
            if not quiet:
                messagebox.showerror(APP_TITLE, "범위와 고급 설정 칸에는 숫자만 넣어 주세요.")
            return False
        if any(n < 0 for n in nums) or region[2] <= 0 or region[3] <= 0:
            if not quiet:
                messagebox.showerror(APP_TITLE, "범위의 가로·세로는 1 이상, 고급 설정의 시간은 0 이상이어야 합니다.")
            return False
        self.s.region = region
        self.s.interval_ms, self.s.gap_ms, self.s.hold_ms, self.s.move_wait_ms = nums
        self.s.restore_cursor = bool(self.v_restore.get())
        self.s.speed_preset = self.v_preset.get()
        config.apply_preset(self.s)
        self.v_speed_label.set(self._speed_label())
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
            except Exception as ex:
                self.log(f"'{e.name}' 의 그림 파일을 읽지 못해 건너뜁니다: {ex}")
        return out

    # ------------------------------------------------------------ 찾아보기 / 시작 / 멈춤
    def test_once(self) -> None:
        if self.runner or not self.save_form():
            return
        targets = [(e, self.image_of(e)) for e in self.s.images if e.enabled]
        if not targets:
            messagebox.showinfo(APP_TITLE, "켜진 이미지가 없습니다. ② 에서 이미지를 먼저 등록하세요.")
            return
        self.root.withdraw()
        self.root.after(300, lambda: self._test_once_run(targets))

    def _test_once_run(self, targets) -> None:
        try:
            with core.screen_grabber() as sct:
                screen = core.grab(sct, self.s.region)
            parts = []
            for e, img in targets:
                n = len(core.find_all(screen, img, e.threshold))
                best = core.best_score(screen, img)
                parts.append(f"{e.name} {n}개 (가장 닮은 곳 {best * 100:.0f}%, 기준 {round(e.threshold * 100)}%)")
            self.log("찾아보기: " + ", ".join(parts))
        except Exception as ex:
            self.log(f"찾아보기 실패: {ex}")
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
            messagebox.showinfo(APP_TITLE, "켜진 이미지가 없습니다. ② 에서 누를 이미지를 먼저 등록하세요.")
            return
        rw, rh = self.s.region[2], self.s.region[3]
        for t in targets:
            if t.image.shape[1] > rw or t.image.shape[0] > rh:
                self.log(f"'{t.name}' 이(가) 찾을 범위보다 커서 찾을 수 없습니다. 범위를 넓혀 주세요.")
        s = self.s
        self.runner = Runner(s.region, targets, s.interval_ms, s.gap_ms, s.hold_ms, s.move_wait_ms,
                             s.restore_cursor,
                             on_round=lambda r: self.q.put(("round", r)),
                             on_end=lambda r: self.q.put(("end", r)))
        self.btn.configure(text="■  멈춤  (F8)")
        self.v_status.set("실행 중… (멈추려면 F8)")
        self.log(f"시작: 이미지 {len(targets)}개를 범위 {s.region} 에서 찾습니다.")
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
        self.v_status.set(f"실행 중: {r.round_no}번째 살핌, 찾음 {r.found} / 누름 {r.clicked}  (멈추려면 F8)")
        for i, e in enumerate(self.s.images):
            if e.enabled and self.tree.exists(str(i)):
                self.tree.set(str(i), "last", str(r.names.get(e.name, 0)))
        if r.clicked:
            self.log(f"{r.round_no}번째 살핌: {r.found}개 찾아 {r.clicked}번 누름")

    def _on_end(self, runner) -> None:
        if runner is not self.runner:
            return
        self.runner = None
        self.btn.configure(text="▶  시작  (F8)")
        self.v_status.set("멈춰 있음")
        if runner.error:
            self.log(f"오류로 멈춤: {runner.error}")
        elif runner.stop_reason:
            self.v_status.set(f"멈춤: '{runner.stop_reason}' 이(가) 보여서 멈췄습니다")
            self.log(f"'{runner.stop_reason}' 이(가) 보여서 매크로를 멈췄습니다.")
        else:
            self.log("멈췄습니다.")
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
    core.set_dpi_aware()
    config.setup_logging()
    logging.info("시작 v%s", VERSION)
    root = tk.Tk()
    App(root)
    root.minsize(640, 520)
    root.mainloop()
