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
    action: str = "click"   # click / stop
    same_spot_clicks: int = 1   # 한 자리에 계속 보일 때 누르는 횟수(0 = 제한 없음)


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
        # 같은 자리 클릭 횟수(이미지마다): 그 이미지가 한 자리에 계속 보이는 동안 그 자리를 누르는 최대 횟수.
        # 0이면 제한 없음. 그 자리에서 이미지가 한 번 사라지면 기록을 지워, 다시 나타나면 새로 누른다.
        self.spots: list[list[int]] = []   # [cx, cy, w, h, 누른 횟수, 이미지 번호]
        self.on_round = on_round
        self.on_end = on_end
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.error: str | None = None
        self.stop_reason: str | None = None   # 멈춤 이미지를 찾아 멈췄으면 그 이름

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    def scan(self, sct) -> tuple[list[core.Hit], float, core.Hit | None]:
        """클릭할 것(왼쪽 위부터 정렬)과, 멈춤 이미지가 보이면 그 하나를 돌려준다."""
        t0 = time.perf_counter()
        screen = core.grab(sct, self.region)
        small = core._small(screen)
        hits: list[core.Hit] = []
        stop_hit = None
        # 멈춤 이미지를 먼저 본다. 보이면 클릭할 것은 찾지 않는다.
        for i, t in enumerate(self.targets):
            if t.action == "stop":
                found = core.find_all(screen, t.image, t.threshold, i, small_screen=small)
                if found:
                    stop_hit = found[0]
                    break
        if stop_hit is None:
            for i, t in enumerate(self.targets):
                if t.action != "stop":
                    hits.extend(core.find_all(screen, t.image, t.threshold, i, small_screen=small))
        return core.order_hits(hits), (time.perf_counter() - t0) * 1000, stop_hit

    def _filter_spots(self, hits: list[core.Hit]) -> list[core.Hit]:
        """같은 자리 클릭 횟수를 채운 자리는 빼고 누를 것만 돌려준다. 이번에 안 보인 자리는 기록에서 지운다."""
        kept: list[list[int]] = []
        todo: list[core.Hit] = []
        for h in hits:
            limit = max(0, int(self.targets[h.index].same_spot_clicks))
            if limit == 0:
                todo.append(h)
                continue
            spot = None
            for sp in self.spots:
                if sp[5] == h.index and abs(sp[0] - h.cx) <= max(sp[2], h.w) // 2 \
                        and abs(sp[1] - h.cy) <= max(sp[3], h.h) // 2:
                    spot = sp
                    break
            if spot is None:
                spot = [h.cx, h.cy, h.w, h.h, 0, h.index]
            else:
                self.spots.remove(spot)
            if spot[4] < limit:
                spot[4] += 1
                todo.append(h)
            kept.append(spot)
        self.spots = kept
        return todo

    def _run(self) -> None:
        rx, ry = self.region[0], self.region[1]
        round_no = 0
        try:
            with core.screen_grabber() as sct:
                while not self.stop_event.is_set():
                    round_no += 1
                    hits, scan_ms, stop_hit = self.scan(sct)
                    if stop_hit is not None:
                        self.stop_reason = self.targets[stop_hit.index].name
                        logging.info("round %d: 멈춤 이미지 '%s' 발견(%.3f) at (%d, %d) → 멈춤", round_no,
                                     self.stop_reason, stop_hit.score, rx + stop_hit.cx, ry + stop_hit.cy)
                        break
                    todo = self._filter_spots(hits)
                    clicked = 0
                    if todo:
                        saved = core.cursor_pos()
                        for k, h in enumerate(todo):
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
                                      for h in todo[:clicked]])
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
