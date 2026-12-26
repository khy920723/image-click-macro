"""점검용 클릭 대상 창. 표식 9개(두 종류)를 그리고, 눌림·뗌을 파일에 적는다.

사용: python tests/e2e/click_target.py <기록 폴더>
- <기록 폴더>/target_info.json : 창 위치와 표식 위치(화면 좌표)
- <기록 폴더>/target_clicks.log : "시각 down|up 표식번호" 한 줄씩
"""
import ctypes
import json
import os
import sys
import time
import tkinter as tk

ctypes.windll.shcore.SetProcessDpiAwareness(2)

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
log = open(os.path.join(out, "target_clicks.log"), "w", encoding="utf-8", buffering=1)

S = 40
# (x, y, 종류) — 같은 줄은 y가 조금씩 달라도 한 줄로 봐야 한다.
MARKS = [
    (320, 40, "A"), (40, 44, "A"), (180, 36, "B"),
    (60, 140, "B"), (400, 146, "A"), (230, 138, "A"),
    (120, 240, "A"), (300, 244, "B"), (440, 236, "A"),
]

root = tk.Tk()
root.title("click-target")
root.geometry("+80+80")
root.attributes("-topmost", True)
cv = tk.Canvas(root, width=520, height=310, bg="#d8d8d8", highlightthickness=0)
cv.pack()
for i in range(0, 520, 37):
    cv.create_line(i, 0, i, 310, fill="#cfcfcf")
for x, y, k in MARKS:
    if k == "A":
        cv.create_rectangle(x, y, x + S, y + S, fill="#ff8800", outline="#000000", width=2)
        cv.create_line(x + 4, y + 4, x + S - 4, y + S - 4, width=3)
        cv.create_line(x + S - 4, y + 4, x + 4, y + S - 4, width=3)
    else:
        cv.create_oval(x, y, x + S, y + S, fill="#2255dd", outline="#000000", width=2)
        cv.create_oval(x + 10, y + 10, x + S - 10, y + S - 10, fill="#ffffff", outline="")
counts = tk.StringVar(value="down 0 / up 0")
tk.Label(root, textvariable=counts).pack()
n = {"down": 0, "up": 0}


def which(ex, ey):
    for i, (x, y, k) in enumerate(MARKS):
        if x <= ex < x + S and y <= ey < y + S:
            return i
    return -1


def ev(kind):
    def h(e):
        n[kind] += 1
        log.write(f"{time.perf_counter():.4f} {kind} {which(e.x, e.y)}\n")
        counts.set(f"down {n['down']} / up {n['up']}")
    return h


cv.bind("<ButtonPress-1>", ev("down"))
cv.bind("<ButtonRelease-1>", ev("up"))


def info():
    ox, oy = cv.winfo_rootx(), cv.winfo_rooty()
    data = {"canvas": [ox, oy, 520, 310],
            "marks": [[ox + x, oy + y, S, S, k] for x, y, k in MARKS]}
    with open(os.path.join(out, "target_info.json"), "w", encoding="utf-8") as f:
        json.dump(data, f)


root.after(800, info)
root.mainloop()
