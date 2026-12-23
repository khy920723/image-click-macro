"""설정 저장: %LOCALAPPDATA%\\image-click-macro\\ 아래 settings.json, images\\, logs\\."""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from logging.handlers import RotatingFileHandler

APP_NAME = "image-click-macro"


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


@dataclass
class Settings:
    region: list = field(default_factory=lambda: [0, 0, 0, 0])   # x, y, w, h (0이면 전체 화면)
    interval_ms: int = 30      # 한 바퀴 살핀 뒤 다음 살피기까지
    gap_ms: int = 10           # 클릭과 클릭 사이
    hold_ms: int = 30          # 단추를 누르고 있는 시간
    move_wait_ms: int = 5      # 마우스를 옮긴 뒤 누르기까지
    restore_cursor: bool = True
    same_spot_clicks: int = 1  # 같은 자리에 이미지가 계속 보일 때 누르는 횟수(0 = 제한 없음)
    images: list = field(default_factory=list)   # ImageEntry 목록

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
            s.images = [ImageEntry(**{k: v for k, v in e.items() if k in ImageEntry.__dataclass_fields__})
                        for e in s.images]
        except Exception:
            logging.exception("설정 파일을 읽지 못해 기본값으로 시작")
            s = Settings()
    return s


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
