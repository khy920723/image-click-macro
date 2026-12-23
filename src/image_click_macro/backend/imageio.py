"""이미지 파일 읽기·쓰기(한글 경로도 됨)."""
from __future__ import annotations

import cv2
import numpy as np


def imread(path: str) -> np.ndarray:
    """한글 경로도 읽는다. BGR 3채널로 돌려준다."""
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError(f"이미지를 읽지 못했습니다: {path}")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    elif img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    return np.ascontiguousarray(img)


def imwrite(path: str, img: np.ndarray) -> None:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise ValueError("PNG로 저장하지 못했습니다")
    buf.tofile(path)


