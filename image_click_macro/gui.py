"""화면: 영역 지정, 이미지 등록, 클릭 설정, 시작/멈춤(F8)."""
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
VERSION = "0.1.7"
FONT = ("맑은 고딕", 9)


def to_photo(bgr) -> tk.PhotoImage:
    ok, png = cv2.imencode(".png", bgr)
    return tk.PhotoImage(data=base64.b64encode(png.tobytes()).decode("ascii"))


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
        self._edit_index: int | None = None   # 숫자 칸(일치 기준·같은 자리)이 가리키는 이미지
        self._preview = None
        self._ov_img = None

        root.title(f"{APP_TITLE} v{VERSION}")
        root.option_add("*Font", FONT)
        style = ttk.Style()
        style.configure(".", font=FONT)
        style.configure("Big.TButton", font=("맑은 고딕", 11, "bold"), padding=6)
        self._build()
        self._refresh_tree()

        self.hotkey = GlobalHotkey(VK_F8, lambda: self.q.put(("toggle", None)))
        if not self.hotkey.start():
            self.log("F8 단축키를 등록하지 못했습니다(다른 프로그램이 쓰는 중). 버튼으로 시작/멈춤 하세요.")
        else:
            self.log("준비됨. F8 로 시작/멈춤 합니다.")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(50, self.poll)

    # ------------------------------------------------------------ 화면 구성
    def _build(self) -> None:
        pad = {"padx": 6, "pady": 3}
        main = ttk.Frame(self.root, padding=6)
        main.pack(fill="both", expand=True)

        # 1. 영역
        f1 = ttk.LabelFrame(main, text="1. 살필 화면 영역", padding=4)
        f1.pack(fill="x", **pad)
        self.v_region = [tk.StringVar(value=str(v)) for v in self.s.region]
        for i, lab in enumerate(["X", "Y", "너비", "높이"]):
            ttk.Label(f1, text=lab).grid(row=0, column=i * 2, sticky="e", padx=(4, 1))
            ttk.Entry(f1, textvariable=self.v_region[i], width=6).grid(row=0, column=i * 2 + 1, padx=(0, 4))
        bf = ttk.Frame(f1)
        bf.grid(row=1, column=0, columnspan=8, sticky="w", pady=(4, 0))
        ttk.Button(bf, text="화면에서 드래그로 지정", command=lambda: self.pick_area("region")).pack(side="left", padx=2)
        ttk.Button(bf, text="전체 화면", command=self.full_screen).pack(side="left", padx=2)

        # 2. 이미지
        f2 = ttk.LabelFrame(main, text="2. 찾을 이미지 (보이는 것을 왼쪽 위부터 전부 클릭)", padding=4)
        f2.pack(fill="both", expand=True, **pad)
        top = ttk.Frame(f2)
        top.pack(fill="both", expand=True)
        cols = ("use", "act", "name", "size", "thr", "same", "fixed", "last")
        self.tree = ttk.Treeview(top, columns=cols, show="headings", height=6, selectmode="browse")
        for c, t, w in zip(cols, ["사용", "동작", "이름", "크기", "기준", "같은 자리", "위치 고정", "발견"],
                           [36, 40, 90, 64, 42, 64, 86, 36]):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center" if c != "name" else "w", stretch=(c == "name"))
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(top, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        self.tree.bind("<Double-1>", lambda e: self.edit_image())
        self.preview = tk.Label(top, width=14, height=6, relief="sunken", text="미리보기", bg="#f4f4f4")
        self.preview.pack(side="left", padx=(6, 0), fill="y")

        b2 = ttk.Frame(f2)
        b2.pack(fill="x", pady=(4, 0))
        ttk.Button(b2, text="파일에서 추가", command=self.add_files).pack(side="left", padx=2)
        ttk.Button(b2, text="화면에서 잘라 추가", command=lambda: self.pick_area("crop")).pack(side="left", padx=2)
        ttk.Button(b2, text="사용 켜기/끄기", command=self.toggle_use).pack(side="left", padx=2)
        ttk.Button(b2, text="클릭/멈춤", command=self.toggle_action).pack(side="left", padx=2)
        ttk.Button(b2, text="수정", command=self.edit_image).pack(side="left", padx=2)
        ttk.Button(b2, text="삭제", command=self.delete_image).pack(side="left", padx=2)
        b3 = ttk.Frame(f2)
        b3.pack(fill="x", pady=(4, 0))
        ttk.Label(b3, text="선택한 이미지의 일치 기준(%)").pack(side="left", padx=2)
        self.v_thr = tk.StringVar(value="90")
        self.sp_thr = ttk.Spinbox(b3, from_=30, to=100, increment=1, width=5, textvariable=self.v_thr,
                                  command=self.apply_thr)
        self.sp_thr.pack(side="left", padx=2)
        self.sp_thr.bind("<Return>", lambda e: self.apply_thr())
        self.sp_thr.bind("<FocusOut>", lambda e: self.apply_thr())
        ttk.Button(b3, text="찾아보기(클릭 없음)", command=self.test_once).pack(side="left", padx=8)
        b4 = ttk.Frame(f2)
        b4.pack(fill="x", pady=(4, 0))
        ttk.Label(b4, text="선택한 이미지의 같은 자리 클릭 횟수").pack(side="left", padx=2)
        self.v_same = tk.StringVar(value="1")
        self.sp_same = ttk.Spinbox(b4, from_=0, to=99, increment=1, width=5, textvariable=self.v_same,
                                   command=self.apply_same)
        self.sp_same.pack(side="left", padx=2)
        self.sp_same.bind("<Return>", lambda e: self.apply_same())
        self.sp_same.bind("<FocusOut>", lambda e: self.apply_same())
        ttk.Label(b4, text="(그 자리에서 사라지면 다시 셈, 0 = 제한 없음)").pack(side="left", padx=2)

        # 3. 클릭 설정
        f3 = ttk.LabelFrame(main, text="3. 클릭 설정 (밀리초)", padding=4)
        f3.pack(fill="x", **pad)
        self.v_interval = tk.StringVar(value=str(self.s.interval_ms))
        self.v_gap = tk.StringVar(value=str(self.s.gap_ms))
        self.v_hold = tk.StringVar(value=str(self.s.hold_ms))
        self.v_move = tk.StringVar(value=str(self.s.move_wait_ms))
        items = [("살피는 간격", self.v_interval), ("클릭 사이", self.v_gap),
                 ("누름 시간", self.v_hold), ("이동 뒤 대기", self.v_move)]
        for i, (lab, var) in enumerate(items):
            ttk.Label(f3, text=lab).grid(row=0, column=i * 2, sticky="e", padx=(4, 1))
            ttk.Entry(f3, textvariable=var, width=6).grid(row=0, column=i * 2 + 1, padx=(0, 4))
        self.v_restore = tk.BooleanVar(value=self.s.restore_cursor)
        ttk.Checkbutton(f3, text="한 바퀴 클릭이 끝나면 마우스를 원래 자리로",
                        variable=self.v_restore).grid(row=1, column=0, columnspan=8, sticky="w", pady=(4, 0))

        # 시작/멈춤
        f4 = ttk.Frame(main)
        f4.pack(fill="x", **pad)
        self.btn = ttk.Button(f4, text="시작 (F8)", style="Big.TButton", command=self.toggle)
        self.btn.pack(side="left")
        self.v_status = tk.StringVar(value="멈춤")
        ttk.Label(f4, textvariable=self.v_status).pack(side="left", padx=10)

        self.logbox = tk.Text(main, height=6, state="disabled", wrap="none", bg="#fafafa")
        self.logbox.pack(fill="both", expand=False, **pad)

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
        msg = "드래그로 살필 영역을 지정하세요" if purpose == "region" else "드래그로 등록할 이미지를 잘라내세요"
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
            self.log(f"영역 지정: X {vx + x0}, Y {vy + y0}, {x1 - x0}×{y1 - y0}")
        elif purpose.startswith("replace:"):
            i = int(purpose.split(":", 1)[1])
            if 0 <= i < len(self.s.images):
                self._replace_image(i, shot[y0:y1, x0:x1].copy())
                self.edit_image(i)
        else:
            crop = shot[y0:y1, x0:x1].copy()
            default = f"이미지 {len(self.s.images) + 1}"
            name = simpledialog.askstring(APP_TITLE, "이미지 이름:", initialvalue=default, parent=self.root)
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
        self.log(f"이미지 추가: {name} ({img.shape[1]}×{img.shape[0]})")
        if open_options:
            self.edit_image(len(self.s.images) - 1)   # 등록하면서 옵션을 정하게 한다

    def add_files(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self.root, title="찾을 이미지 고르기",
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
                             values=("✔" if e.enabled else "", self.act_text(e), e.name, size, f"{round(e.threshold * 100)}%",
                                     self.same_text(e), self.fixed_text(e), ""))
        if select is not None and 0 <= select < len(self.s.images):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))

    def selected(self) -> int | None:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def on_select(self) -> None:
        i = self.selected()
        if i is None:
            return
        e = self.s.images[i]
        self._edit_index = i
        self._loading_thr = True
        self.v_thr.set(str(round(e.threshold * 100)))
        self.v_same.set(str(e.same_spot_clicks))
        self._loading_thr = False
        try:
            img = self.image_of(e)
            h, w = img.shape[:2]
            scale = min(1.0, 110 / max(w, h))
            if scale < 1.0:
                img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            self._preview = to_photo(img)
            self.preview.configure(image=self._preview, text="", width=120, height=110)
        except Exception:
            self.preview.configure(image="", text="파일 없음")

    def apply_thr(self) -> None:
        if self._loading_thr:
            return
        i = self._edit_index
        if i is None or i >= len(self.s.images):
            return
        try:
            v = int(float(self.v_thr.get()))
        except ValueError:
            return
        v = max(30, min(100, v))
        self.s.images[i].threshold = v / 100
        config.save(self.s)
        self.tree.set(str(i), "thr", f"{v}%")

    @staticmethod
    def fixed_text(e) -> str:
        if e.fixed_mode == "count":
            return f"{e.fixed_clicks}번"
        if e.fixed_mode == "max":
            return f"연타 {e.fixed_seconds:g}초 {'단독' if e.fixed_exclusive else '함께'}"
        return "-"

    @staticmethod
    def same_text(e) -> str:
        return "제한 없음" if e.same_spot_clicks == 0 else f"{e.same_spot_clicks}회"

    def apply_same(self) -> None:
        if self._loading_thr:
            return
        i = self._edit_index
        if i is None or i >= len(self.s.images):
            return
        try:
            v = int(float(self.v_same.get()))
        except ValueError:
            return
        v = max(0, min(99, v))
        self.s.images[i].same_spot_clicks = v
        config.save(self.s)
        self.tree.set(str(i), "same", self.same_text(self.s.images[i]))

    def toggle_use(self) -> None:
        i = self.selected()
        if i is None:
            return
        e = self.s.images[i]
        e.enabled = not e.enabled
        config.save(self.s)
        self.tree.set(str(i), "use", "✔" if e.enabled else "")

    @staticmethod
    def act_text(e) -> str:
        return "멈춤" if e.action == "stop" else "클릭"

    def toggle_action(self) -> None:
        """클릭 이미지 ↔ 멈춤 이미지(찾으면 매크로를 멈춤)."""
        i = self.selected()
        if i is None or self.runner:
            return
        e = self.s.images[i]
        e.action = "click" if e.action == "stop" else "stop"
        config.save(self.s)
        self.tree.set(str(i), "act", self.act_text(e))
        self.log(f"'{e.name}' → {'찾으면 매크로를 멈춤' if e.action == 'stop' else '찾으면 클릭'}")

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
        self.log(f"'{e.name}' 그림을 바꿈 ({img.shape[1]}×{img.shape[0]})")

    def edit_image(self, index: int | None = None) -> None:
        """등록 이미지의 이름·사용·동작·일치 기준·같은 자리 클릭 횟수·그림을 고치는 창."""
        i = self.selected() if index is None else index
        if i is None or self.runner or not (0 <= i < len(self.s.images)):
            if i is None and not self.runner:
                messagebox.showinfo(APP_TITLE, "수정할 이미지를 목록에서 고르세요.")
            return
        e = self.s.images[i]
        dlg = tk.Toplevel(self.root)
        dlg.title(f"이미지 수정 - {e.name}")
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

        try:
            img = self.image_of(e)
            h, w = img.shape[:2]
            scale = min(1.0, 140 / max(w, h))
            if scale < 1.0:
                img = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
            dlg._photo = to_photo(img)
            ttk.Label(frm, image=dlg._photo, relief="sunken").grid(row=0, column=2, rowspan=5, padx=(12, 0), sticky="n")
            ttk.Label(frm, text=f"{w}×{h}").grid(row=5, column=2, padx=(12, 0), sticky="n")
        except Exception:
            ttk.Label(frm, text="파일 없음").grid(row=0, column=2, rowspan=5, padx=(12, 0))

        ttk.Label(frm, text="이름").grid(row=0, column=0, sticky="e", pady=3)
        ent = ttk.Entry(frm, textvariable=v_name, width=22)
        ent.grid(row=0, column=1, sticky="w", pady=3)
        ttk.Checkbutton(frm, text="사용", variable=v_use).grid(row=1, column=1, sticky="w", pady=3)
        ttk.Label(frm, text="동작").grid(row=2, column=0, sticky="e", pady=3)
        af = ttk.Frame(frm)
        af.grid(row=2, column=1, sticky="w", pady=3)
        ttk.Radiobutton(af, text="찾으면 클릭", value="click", variable=v_act).pack(side="left")
        ttk.Radiobutton(af, text="찾으면 멈춤", value="stop", variable=v_act).pack(side="left", padx=(8, 0))
        ttk.Label(frm, text="일치 기준(%)").grid(row=3, column=0, sticky="e", pady=3)
        ttk.Spinbox(frm, from_=30, to=100, increment=1, width=6, textvariable=v_thr).grid(
            row=3, column=1, sticky="w", pady=3)
        ttk.Label(frm, text="같은 자리 클릭 횟수").grid(row=4, column=0, sticky="e", pady=3)
        sf = ttk.Frame(frm)
        sf.grid(row=4, column=1, sticky="w", pady=3)
        ttk.Spinbox(sf, from_=0, to=99, increment=1, width=6, textvariable=v_same).pack(side="left")
        ttk.Label(sf, text="(0 = 제한 없음)").pack(side="left", padx=(6, 0))
        ttk.Label(frm, text="위치 고정 클릭").grid(row=5, column=0, sticky="e", pady=3)
        ff = ttk.Frame(frm)
        ff.grid(row=5, column=1, sticky="w", pady=3)
        ttk.Radiobutton(ff, text="사용 안 함", value=False, variable=v_fon).pack(side="left")
        ttk.Radiobutton(ff, text="사용함", value=True, variable=v_fon).pack(side="left", padx=(8, 0))
        ttk.Label(frm, text="클릭 수").grid(row=6, column=0, sticky="e", pady=3)
        cf = ttk.Frame(frm)
        cf.grid(row=6, column=1, sticky="w", pady=3)
        sp_fcnt = ttk.Spinbox(cf, from_=1, to=999, increment=1, width=6, textvariable=v_fcnt)
        sp_fcnt.pack(side="left")
        ttk.Label(cf, text="번").pack(side="left", padx=(3, 10))
        cb_fmax = ttk.Checkbutton(cf, text="최대(정한 시간 동안 연타)", variable=v_fmax)
        cb_fmax.pack(side="left")
        lb_fsec = ttk.Label(frm, text="연타 시간(초)")
        lb_fsec.grid(row=7, column=0, sticky="e", pady=3)
        mf = ttk.Frame(frm)
        mf.grid(row=7, column=1, sticky="w", pady=3)
        sp_fsec = ttk.Spinbox(mf, from_=0.5, to=600, increment=0.5, width=6, textvariable=v_fsec)
        sp_fsec.pack(side="left")
        ttk.Label(frm, text="연타 중 다른 이미지").grid(row=8, column=0, sticky="e", pady=3)
        xf = ttk.Frame(frm)
        xf.grid(row=8, column=1, sticky="w", pady=3)
        rb1 = ttk.Radiobutton(xf, text="고정 자리만 누름", value=True, variable=v_fexc)
        rb1.pack(side="left")
        rb2 = ttk.Radiobutton(xf, text="함께 찾아 누름", value=False, variable=v_fexc)
        rb2.pack(side="left", padx=(8, 0))
        ttk.Label(frm, text="위치 고정을 쓰면 같은 자리 클릭 횟수 대신 이 설정을 따릅니다.",
                  foreground="#666").grid(row=9, column=0, columnspan=2, sticky="w", pady=(0, 3))

        def sync_fixed(*_):
            on, mx = bool(v_fon.get()), bool(v_fmax.get())
            cb_fmax.configure(state="normal" if on else "disabled")
            sp_fcnt.configure(state="normal" if on and not mx else "disabled")
            for w_ in (sp_fsec, rb1, rb2):
                w_.configure(state="normal" if on and mx else "disabled")
        v_fon.trace_add("write", sync_fixed)
        v_fmax.trace_add("write", sync_fixed)
        sync_fixed()
        rf = ttk.Frame(frm)
        rf.grid(row=10, column=0, columnspan=2, sticky="w", pady=(8, 3))
        ttk.Label(rf, text="그림 바꾸기:").pack(side="left")

        def collect() -> bool:
            name = v_name.get().strip()
            try:
                thr = int(float(v_thr.get()))
                same = int(float(v_same.get()))
                fsec = float(v_fsec.get())
                fcnt = int(float(v_fcnt.get()))
            except ValueError:
                messagebox.showerror(APP_TITLE, "일치 기준·같은 자리 클릭 횟수·클릭 수·연타 시간에는 숫자를 넣어 주세요.", parent=dlg)
                return False
            if not (1 <= fcnt <= 999):
                messagebox.showerror(APP_TITLE, "위치 고정 클릭 수는 1~999번입니다.", parent=dlg)
                return False
            if not (0.1 <= fsec <= 600):
                messagebox.showerror(APP_TITLE, "연타 시간은 0.1~600초입니다.", parent=dlg)
                return False
            if not name:
                messagebox.showerror(APP_TITLE, "이름을 넣어 주세요.", parent=dlg)
                return False
            if not (30 <= thr <= 100) or not (0 <= same <= 99):
                messagebox.showerror(APP_TITLE, "일치 기준은 30~100, 같은 자리 클릭 횟수는 0~99 입니다.", parent=dlg)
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
                self.log(f"'{e.name}' 수정: {'사용' if e.enabled else '안 씀'}, {self.act_text(e)}, "
                         f"기준 {round(e.threshold * 100)}%, 같은 자리 {self.same_text(e)}, 위치 고정 {self.fixed_text(e)}")
                close()

        def from_file():
            path = filedialog.askopenfilename(parent=dlg, title="바꿀 그림 고르기",
                                              filetypes=[("이미지", "*.png *.jpg *.jpeg *.bmp"), ("모든 파일", "*.*")])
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

        ttk.Button(rf, text="파일에서", command=from_file).pack(side="left", padx=(6, 2))
        ttk.Button(rf, text="화면에서 잘라", command=from_screen).pack(side="left", padx=2)
        bf = ttk.Frame(frm)
        bf.grid(row=11, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(bf, text="저장", command=save).pack(side="left", padx=2)
        ttk.Button(bf, text="취소", command=close).pack(side="left", padx=2)
        dlg.bind("<Return>", lambda ev: save())
        dlg.bind("<Escape>", lambda ev: close())
        dlg.protocol("WM_DELETE_WINDOW", close)
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + 40
        y = self.root.winfo_rooty() + 80
        dlg.geometry(f"+{x}+{y}")
        dlg.grab_set()
        ent.focus_set()

    def delete_image(self) -> None:
        i = self.selected()
        if i is None or self.runner:
            return
        e = self.s.images[i]
        if not messagebox.askyesno(APP_TITLE, f"'{e.name}' 을(를) 목록에서 지울까요?"):
            return
        self.s.images.pop(i)
        self._edit_index = None
        self.cache.pop(e.file, None)
        try:
            os.remove(os.path.join(config.images_dir(), e.file))
        except OSError:
            pass
        config.save(self.s)
        self.preview.configure(image="", text="미리보기")
        self._refresh_tree()

    # ------------------------------------------------------------ 설정 값
    def save_form(self, quiet: bool = False) -> bool:
        try:
            region = [int(v.get()) for v in self.v_region]
            nums = [int(v.get()) for v in (self.v_interval, self.v_gap, self.v_hold, self.v_move)]
        except ValueError:
            if not quiet:
                messagebox.showerror(APP_TITLE, "영역과 클릭 설정에는 숫자만 넣어 주세요.")
            return False
        if any(n < 0 for n in nums) or region[2] <= 0 or region[3] <= 0:
            if not quiet:
                messagebox.showerror(APP_TITLE, "영역 너비·높이는 1 이상, 시간은 0 이상이어야 합니다.")
            return False
        self.s.region = region
        self.s.interval_ms, self.s.gap_ms, self.s.hold_ms, self.s.move_wait_ms = nums
        self.s.restore_cursor = bool(self.v_restore.get())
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
                self.log(f"'{e.name}' 을(를) 읽지 못해 건너뜀: {ex}")
        return out

    # ------------------------------------------------------------ 찾아보기 / 시작 / 멈춤
    def test_once(self) -> None:
        if self.runner or not self.save_form():
            return
        targets = [(e, self.image_of(e)) for e in self.s.images if e.enabled]
        if not targets:
            messagebox.showinfo(APP_TITLE, "사용 중인 이미지가 없습니다.")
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
                parts.append(f"{e.name}: {n}개 (가장 닮은 곳 {best * 100:.1f}%)")
            self.log("찾아보기 → " + ", ".join(parts))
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
            messagebox.showinfo(APP_TITLE, "사용 중인 이미지가 없습니다. 이미지를 먼저 등록하세요.")
            return
        rw, rh = self.s.region[2], self.s.region[3]
        for t in targets:
            if t.image.shape[1] > rw or t.image.shape[0] > rh:
                self.log(f"'{t.name}' 이(가) 영역보다 커서 찾을 수 없습니다.")
        s = self.s
        self.runner = Runner(s.region, targets, s.interval_ms, s.gap_ms, s.hold_ms, s.move_wait_ms,
                             s.restore_cursor,
                             on_round=lambda r: self.q.put(("round", r)),
                             on_end=lambda r: self.q.put(("end", r)))
        self.btn.configure(text="멈춤 (F8)")
        self.v_status.set("실행 중…")
        self.log(f"시작: 이미지 {len(targets)}장, 영역 {s.region}")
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
        self.v_status.set(f"실행 중: {r.round_no}바퀴, 이번 발견 {r.found} / 클릭 {r.clicked} (찾기 {r.scan_ms:.0f}ms)")
        for i, e in enumerate(self.s.images):
            if e.enabled and self.tree.exists(str(i)):
                self.tree.set(str(i), "last", str(r.names.get(e.name, 0)))
        if r.clicked:
            self.log(f"{r.round_no}바퀴: 발견 {r.found}, 클릭 {r.clicked}")

    def _on_end(self, runner) -> None:
        if runner is not self.runner:
            return
        self.runner = None
        self.btn.configure(text="시작 (F8)")
        self.v_status.set("멈춤")
        if runner.error:
            self.log(f"오류로 멈춤: {runner.error}")
        elif runner.stop_reason:
            self.v_status.set(f"멈춤 ('{runner.stop_reason}' 발견)")
            self.log(f"멈춤 이미지 '{runner.stop_reason}' 을(를) 찾아 멈췄습니다.")
        else:
            self.log("멈춤")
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
    root.minsize(560, 600)
    root.mainloop()
