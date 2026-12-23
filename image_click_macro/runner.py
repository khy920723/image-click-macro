"""감시 반복: 영역을 찍고, 등록 이미지를 모두 찾고, 왼쪽 위부터 차례로 클릭한다."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import numpy as np

from . import core


@dataclass
class Target:
    name: str
    image: np.ndarray
    threshold: float


@dataclass
class RoundResult:
    round_no: int
    found: int
    clicked: int
    scan_ms: float
    names: dict          # 이름 -> 발견 수


class Runner:
    def __init__(self, region, targets: list[Target], interval_ms: int, gap_ms: int,
                 hold_ms: int, move_wait_ms: int, restore_cursor: bool, on_round=None, on_end=None):
        self.region = tuple(int(v) for v in region)
        self.targets = targets
        self.interval = max(0, interval_ms) / 1000
        self.gap = max(0, gap_ms) / 1000
        self.hold_ms = max(1, hold_ms)
        self.move_wait_ms = max(0, move_wait_ms)
        self.restore_cursor = restore_cursor
        self.on_round = on_round
        self.on_end = on_end
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.error: str | None = None

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    def scan(self, sct) -> tuple[list[core.Hit], float]:
        t0 = time.perf_counter()
        screen = core.grab(sct, self.region)
        small = core._small(screen)
        hits: list[core.Hit] = []
        for i, t in enumerate(self.targets):
            hits.extend(core.find_all(screen, t.image, t.threshold, i, small_screen=small))
        return core.order_hits(hits), (time.perf_counter() - t0) * 1000

    def _run(self) -> None:
        rx, ry = self.region[0], self.region[1]
        round_no = 0
        try:
            with core.screen_grabber() as sct:
                while not self.stop_event.is_set():
                    round_no += 1
                    hits, scan_ms = self.scan(sct)
                    clicked = 0
                    if hits:
                        saved = core.cursor_pos()
                        for k, h in enumerate(hits):
                            if self.stop_event.is_set():
                                break
                            if k and self.gap:
                                core.precise_sleep(self.gap)
                            core.click(rx + h.cx, ry + h.cy, self.move_wait_ms, self.hold_ms)
                            clicked += 1
                        if self.restore_cursor:
                            core.move_to(*saved)
                        logging.info("round %d: found %d clicked %d scan %.0fms at %s", round_no, len(hits),
                                     clicked, scan_ms,
                                     [(rx + h.cx, ry + h.cy, self.targets[h.index].name, round(h.score, 3))
                                      for h in hits[:clicked]])
                    names: dict = {}
                    for h in hits:
                        n = self.targets[h.index].name
                        names[n] = names.get(n, 0) + 1
                    if self.on_round:
                        self.on_round(RoundResult(round_no, len(hits), clicked, scan_ms, names))
                    self.stop_event.wait(self.interval)
        except Exception as e:  # 화면 캡처 실패 등
            logging.exception("감시 중 오류")
            self.error = str(e)
        finally:
            if self.on_end:
                self.on_end(self)
