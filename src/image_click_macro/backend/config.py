"""설정 저장: %LOCALAPPDATA%\\image-click-macro\\ 아래 settings.json, images\\, logs\\."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from logging.handlers import RotatingFileHandler

APP_NAME = "image-click-macro"
THEMES = ("auto", "light", "dark")   # 화면 밝기: Windows 설정 따라 / 밝게 / 어둡게


def data_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, APP_NAME)
    os.makedirs(os.path.join(d, "images"), exist_ok=True)
    os.makedirs(os.path.join(d, "logs"), exist_ok=True)
    return d


def images_dir() -> str:
    return os.path.join(data_dir(), "images")


@dataclass
class ImageEntry:
    file: str                 # images\ 안의 파일 이름
    name: str
    threshold: float = 0.90   # 0~1
    enabled: bool = True
    action: str = "click"     # click: 찾으면 클릭 / stop: 찾으면 매크로를 멈춤(클릭하지 않음)
    same_spot_clicks: int = 1 # 이 이미지가 한 자리에 계속 보일 때 그 자리를 누르는 횟수(0 = 제한 없음)
    fixed_mode: str = "off"   # 위치 고정 클릭: off(사용 안 함) / count(정한 횟수) / max(정한 시간 동안 연타)
    fixed_clicks: int = 1     # count 일 때 그 자리를 누르는 횟수
    fixed_seconds: float = 3.0  # max 연타 시간(초)
    fixed_exclusive: bool = True  # max 연타 중 True: 고정 자리만 / False: 다른 이미지도 함께


@dataclass
class Settings:
    region: list = field(default_factory=lambda: [0, 0, 0, 0])   # x, y, w, h (0이면 전체 화면)
    speed_preset: str = "custom"   # custom(직접 입력) / light / balanced / fast / veryfast — PRESETS 참고
    interval_ms: int = 30      # 한 바퀴 살핀 뒤 다음 살피기까지
    gap_ms: int = 10           # 클릭과 클릭 사이
    hold_ms: int = 30          # 단추를 누르고 있는 시간
    move_wait_ms: int = 5      # 마우스를 옮긴 뒤 누르기까지
    restore_cursor: bool = True
    same_spot_clicks: int = 1  # (v0.1.2~0.1.3의 전체 설정. 지금은 이미지마다 둔다. 옛 설정을 옮길 때만 쓴다)
    images: list = field(default_factory=list)   # ImageEntry 목록
    theme: str = "auto"       # 화면 밝기: THEMES 참고

    def entries(self) -> list[ImageEntry]:
        return [e if isinstance(e, ImageEntry) else ImageEntry(**e) for e in self.images]


def settings_path() -> str:
    return os.path.join(data_dir(), "settings.json")


def load() -> Settings:
    p = settings_path()
    s = Settings()
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                raw = json.load(f)
            known = {k: v for k, v in raw.items() if k in Settings.__dataclass_fields__}
            s = Settings(**known)
            old_same = raw.get("same_spot_clicks")
            imgs = []
            for e in s.images:
                if "same_spot_clicks" not in e and old_same is not None:
                    e = dict(e, same_spot_clicks=old_same)
                if e.get("fixed_mode") == "once":      # v0.1.6 의 '1번' → 횟수 1
                    e = dict(e, fixed_mode="count", fixed_clicks=1)
                imgs.append(ImageEntry(**{k: v for k, v in e.items() if k in ImageEntry.__dataclass_fields__}))
            s.images = imgs
        except Exception:
            logging.exception("설정 파일을 읽지 못해 기본값으로 시작")
            s = Settings()
    if s.speed_preset not in PRESETS:
        s.speed_preset = "custom"
    if s.theme not in THEMES:
        s.theme = "auto"
    apply_preset(s)
    return s


# 고정 세팅(속도). 실측: tests/bench/bench_speed.py·bench_latency.py, 12 논리 코어 PC, 범위 590×305, 이미지 4개(동시 찾기),
# 2026-12-23(v0.2.2). 알아채기 = 표식이 나타난 뒤 처음 찾기까지.
#   가벼움  간격 150ms → 초당 5.8번, CPU 한 코어의 18%(전체 1.5%), 알아채기 평균 104ms(최대 181)
#   균형    간격  30ms → 초당 19번,  CPU 48%(전체 4.0%),  평균 37ms(최대 59)
#   빠름    간격   0ms → 초당 58번,  CPU 128%(전체 10.6%), 평균 23ms(최대 100)
#   매우 빠름 간격 0, 사이 0, 옮긴 뒤 1ms → 살피기는 빠름과 같고, 점검 창 9곳을 계속 누를 때 4.6초에 120번(빠름 88번)
# 누르고 있는 시간(hold)은 게임이 클릭을 놓치지 않게 모든 세팅에서 30ms 이상으로 둔다.
PRESETS: dict[str, dict] = {
    "light":    {"interval_ms": 150, "gap_ms": 20, "hold_ms": 40, "move_wait_ms": 10},
    "balanced": {"interval_ms": 30, "gap_ms": 10, "hold_ms": 30, "move_wait_ms": 5},
    "fast":     {"interval_ms": 0, "gap_ms": 5, "hold_ms": 30, "move_wait_ms": 3},
    # 매우 빠름: 빠름에서 누르기 사이 쉼을 없애고 옮긴 뒤 기다림을 1ms 로. 같은 시간에 약 36% 더 누른다.
    "veryfast": {"interval_ms": 0, "gap_ms": 0, "hold_ms": 30, "move_wait_ms": 1},
}


def apply_preset(s: "Settings") -> None:
    """고정 세팅을 골랐으면 그 값으로 맞춘다(직접 입력이면 그대로)."""
    for k, v in PRESETS.get(s.speed_preset, {}).items():
        setattr(s, k, v)


def save(s: Settings) -> None:
    raw = asdict(s)
    raw["images"] = [asdict(e) if isinstance(e, ImageEntry) else e for e in s.images]
    tmp = settings_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    os.replace(tmp, settings_path())


def setup_logging() -> None:
    h = RotatingFileHandler(os.path.join(data_dir(), "logs", "app.log"),
                            maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(h)
