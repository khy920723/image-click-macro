"""감시 반복: 영역을 찍고, 등록 이미지를 모두 찾고, 왼쪽 위부터 차례로 클릭한다."""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
import time
from dataclasses import dataclass

import numpy as np

from . import capture, matcher, mouse


@dataclass
class Target:
    name: str
    image: np.ndarray
    threshold: float
    action: str = "click"   # click / stop
    same_spot_clicks: int = 1   # 한 자리에 계속 보일 때 누르는 횟수(0 = 제한 없음)
    fixed_mode: str = "off"     # 위치 고정 클릭: off(사용 안 함) / count(그 자리를 정한 횟수) / max(정한 시간 동안 연타)
    fixed_seconds: float = 3.0  # max 일 때 연타 시간(초)
    fixed_exclusive: bool = True  # max 연타 중 True: 고정 자리만 누름 / False: 다른 이미지도 함께 찾아 누름
    fixed_clicks: int = 1       # count 일 때 누르는 횟수


BURST_SLICE = 0.15        # 함께 누름 연타: 한 바퀴마다 고정 자리를 연타하는 시간(초)
BURST_STOP_CHECK = 0.2    # 고정 자리만 연타: 멈춤 이미지를 살피는 간격(초)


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
        # 이미지가 여럿이면 동시에 찾는다(OpenCV 는 찾는 동안 GIL 을 놓는다). 결과는 같고 시간만 준다.
        n = len(targets)
        self.pool = ThreadPoolExecutor(max_workers=min(8, n)) if n > 1 else None
        # 같은 자리 클릭 횟수(이미지마다): 그 이미지가 한 자리에 계속 보이는 동안 그 자리를 누르는 최대 횟수.
        # 0이면 제한 없음. 그 자리에서 이미지가 한 번 사라지면 기록을 지워, 다시 나타나면 새로 누른다.
        self.spots: list[list[int]] = []   # [cx, cy, w, h, 누른 횟수, 이미지 번호]
        self.on_round = on_round
        self.on_end = on_end
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.error: str | None = None
        self.stop_reason: str | None = None   # 멈춤 이미지를 찾아 멈췄으면 그 이름
        self.bursts: list[list] = []   # 함께 누름 연타 중인 자리: [x, y, 끝 시각, 이름, 누른 수]
        self._pending: dict = {}       # 이번 바퀴에 누를 Hit id -> 그 자리 기록

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    def _find_many(self, screen, small, items):
        """items=[(번호, Target)] 를 찾아 번호 순서대로 결과 목록을 돌려준다."""
        if self.pool is None or len(items) < 2:
            return [matcher.find_all(screen, t.image, t.threshold, i, small_screen=small) for i, t in items]
        futs = [self.pool.submit(matcher.find_all, screen, t.image, t.threshold, i, small) for i, t in items]
        return [f.result() for f in futs]

    def scan(self, sct) -> tuple[list[matcher.Hit], float, matcher.Hit | None]:
        """클릭할 것(왼쪽 위부터 정렬)과, 멈춤 이미지가 보이면 그 하나를 돌려준다."""
        t0 = time.perf_counter()
        screen = sct.grab()
        small = matcher._small(screen)
        hits: list[matcher.Hit] = []
        stop_hit = None
        # 멈춤 이미지를 먼저 본다. 보이면 클릭할 것은 찾지 않는다.
        stops = [(i, t) for i, t in enumerate(self.targets) if t.action == "stop"]
        for found in self._find_many(screen, small, stops):
            if found:
                stop_hit = found[0]
                break
        if stop_hit is None:
            clicks = [(i, t) for i, t in enumerate(self.targets) if t.action != "stop"]
            for found in self._find_many(screen, small, clicks):
                hits.extend(found)
        return matcher.order_hits(hits), (time.perf_counter() - t0) * 1000, stop_hit

    def _filter_spots(self, hits: list[matcher.Hit]) -> list[matcher.Hit]:
        """같은 자리 클릭 횟수를 채운 자리는 빼고 누를 것만 돌려준다. 이번에 안 보인 자리는 기록에서 지운다."""
        kept: list[list[int]] = []
        todo: list[matcher.Hit] = []
        self._pending = {}
        for h in hits:
            t = self.targets[h.index]
            # 위치 고정 클릭을 쓰면 그쪽이 우선: 한 자리에 한 번(1번 클릭 또는 연타 한 번)만.
            limit = 1 if t.fixed_mode in ("count", "max") else max(0, int(t.same_spot_clicks))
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
                self._pending[id(h)] = spot
            kept.append(spot)
        self.spots = kept
        return todo

    def _undo_unclicked(self, todo: list[matcher.Hit], done: list[matcher.Hit]) -> None:
        """이번 바퀴에 누르지 못한 것(연타·멈춤으로 끊김)은 센 것을 되돌려 다음 바퀴에 누르게 한다."""
        done_ids = {id(h) for h in done}
        for h in todo:
            if id(h) not in done_ids and id(h) in self._pending:
                self._pending[id(h)][4] -= 1
        self._pending.clear()

    def _check_stop(self, sct) -> matcher.Hit | None:
        """멈춤 이미지만 살핀다(연타 중에 쓴다)."""
        stops = [(i, t) for i, t in enumerate(self.targets) if t.action == "stop"]
        if not stops:
            return None
        screen = sct.grab()
        small = matcher._small(screen)
        for found in self._find_many(screen, small, stops):
            if found:
                return found[0]
        return None

    def _click_once(self, x: int, y: int) -> None:
        mouse.click(x, y, self.move_wait_ms, self.hold_ms)
        if self.gap:
            mouse.precise_sleep(self.gap)

    def _burst_exclusive(self, sct, x: int, y: int, t: Target, round_no: int) -> matcher.Hit | None:
        """고정 자리만 정한 시간 동안 연타한다. 멈춤 이미지가 보이면 그 Hit 를 돌려준다."""
        end = time.perf_counter() + max(0.0, t.fixed_seconds)
        next_check = time.perf_counter() + BURST_STOP_CHECK
        n = 0
        stop_hit = None
        while time.perf_counter() < end and not self.stop_event.is_set():
            self._click_once(x, y)
            n += 1
            if time.perf_counter() >= next_check:
                stop_hit = self._check_stop(sct)
                if stop_hit is not None:
                    break
                next_check = time.perf_counter() + BURST_STOP_CHECK
        logging.info("round %d: 위치 고정 연타(고정 자리만) '%s' at (%d, %d) %.1f초, %d번", round_no, t.name, x, y,
                     t.fixed_seconds, n)
        return stop_hit

    def _run_bursts(self) -> int:
        """함께 누름 연타 중인 자리를 이번 바퀴 몫(BURST_SLICE)만큼 연타한다."""
        n = 0
        slice_end = time.perf_counter() + BURST_SLICE
        while self.bursts and not self.stop_event.is_set():
            now = time.perf_counter()
            for b in list(self.bursts):
                if now >= b[2]:
                    logging.info("위치 고정 연타(함께 누름) 끝 '%s' at (%d, %d) %d번", b[3], b[0], b[1], b[4])
                    self.bursts.remove(b)
            if not self.bursts or now >= slice_end:
                break
            for b in self.bursts:      # 연타 중인 자리를 돌아가며 한 번씩
                if self.stop_event.is_set():
                    break
                self._click_once(b[0], b[1])
                b[4] += 1
                n += 1
        return n

    def _run(self) -> None:
        rx, ry = self.region[0], self.region[1]
        round_no = 0
        t_begin = time.perf_counter()
        try:
            sct = capture.Capture(self.region)
            try:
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
                    done: list[matcher.Hit] = []
                    if todo or self.bursts:
                        saved = mouse.cursor_pos()
                        for k, h in enumerate(todo):
                            if self.stop_event.is_set():
                                break
                            t = self.targets[h.index]
                            x, y = rx + h.cx, ry + h.cy
                            if t.fixed_mode == "max" and t.fixed_exclusive:
                                # 고정 자리만 연타: 끝나면 이번 바퀴의 나머지는 오래된 것이므로 다시 살핀다.
                                stop_hit = self._burst_exclusive(sct, x, y, t, round_no)
                                done.append(h)
                                clicked += 1
                                break
                            if t.fixed_mode == "max":
                                # 함께 누름 연타: 한 번 누르고, 이후 바퀴마다 정한 시간까지 이어서 연타한다.
                                self.bursts.append([x, y, time.perf_counter() + max(0.0, t.fixed_seconds), t.name, 0])
                                logging.info("round %d: 위치 고정 연타(함께 누름) 시작 '%s' at (%d, %d) %.1f초",
                                             round_no, t.name, x, y, t.fixed_seconds)
                            if k and self.gap:
                                mouse.precise_sleep(self.gap)
                            mouse.click(x, y, self.move_wait_ms, self.hold_ms)
                            done.append(h)
                            clicked += 1
                            if t.fixed_mode == "count":
                                # 위치 고정 횟수: 그 자리를 정한 횟수만큼 이어서 누른다(첫 번은 위에서 눌렀다).
                                for _ in range(max(1, int(t.fixed_clicks)) - 1):
                                    if self.stop_event.is_set():
                                        break
                                    if self.gap:
                                        mouse.precise_sleep(self.gap)
                                    mouse.click(x, y, self.move_wait_ms, self.hold_ms)
                                    clicked += 1
                        self._undo_unclicked(todo, done)
                        clicked += self._run_bursts()
                        if self.restore_cursor:
                            mouse.move_to(*saved)
                        if done:
                            logging.info("round %d: found %d clicked %d scan %.0fms at %s", round_no, len(hits),
                                         clicked, scan_ms,
                                         [(rx + h.cx, ry + h.cy, self.targets[h.index].name, round(h.score, 3))
                                          for h in done])
                        if stop_hit is not None:
                            self.stop_reason = self.targets[stop_hit.index].name
                            logging.info("round %d: 연타 중 멈춤 이미지 '%s' 발견 → 멈춤", round_no, self.stop_reason)
                            break
                    names: dict = {}
                    for h in hits:
                        n = self.targets[h.index].name
                        names[n] = names.get(n, 0) + 1
                    if self.on_round:
                        self.on_round(RoundResult(round_no, len(hits), clicked, scan_ms, names))
                    self.stop_event.wait(self.interval)
            finally:
                sct.close()
        except Exception as e:  # 화면 캡처 실패 등
            logging.exception("감시 중 오류")
            self.error = str(e)
        finally:
            el = time.perf_counter() - t_begin
            logging.info("감시 끝: %d바퀴, %.1f초 (초당 %.1f바퀴)", round_no, el, round_no / el if el > 0 else 0)
            if self.pool is not None:
                self.pool.shutdown(wait=False)
            if self.on_end:
                self.on_end(self)
