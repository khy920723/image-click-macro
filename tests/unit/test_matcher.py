"""찾기와 순서 정하기 시험(합성 그림만 쓴다. 화면·마우스를 쓰지 않음)."""
import unittest

import numpy as np

from image_click_macro.backend import matcher
from image_click_macro.backend.matcher import Hit


def make_mark(size: int, color) -> np.ndarray:
    """가운데에 흰 네모가 있는 색 표식(단색이 아니어야 상관계수로 찾는다)."""
    m = np.zeros((size, size, 3), np.uint8)
    m[:] = color
    q = size // 4
    m[q:size - q, q:size - q] = (255, 255, 255)
    return m


def canvas_with(marks, h=300, w=500) -> np.ndarray:
    rng = np.random.default_rng(1)
    c = rng.integers(0, 60, (h, w, 3), dtype=np.uint8)   # 어두운 잡음 배경
    for img, (x, y) in marks:
        c[y:y + img.shape[0], x:x + img.shape[1]] = img
    return c


class FindAllTest(unittest.TestCase):
    def test_finds_every_copy_small(self):
        mark = make_mark(20, (0, 140, 255))          # 24px 보다 작음: 원래 크기로만 찾는다
        spots = [(10, 10), (200, 40), (400, 250)]
        hits = matcher.find_all(canvas_with([(mark, p) for p in spots]), mark, 0.9)
        self.assertEqual(sorted((h.cx, h.cy) for h in hits), sorted((x + 10, y + 10) for x, y in spots))

    def test_finds_every_copy_coarse(self):
        mark = make_mark(60, (255, 80, 0))           # 큰 그림: 축소 화면에서 후보를 찾고 원래 크기로 확인
        spots = [(5, 5), (300, 30), (150, 200)]
        hits = matcher.find_all(canvas_with([(mark, p) for p in spots]), mark, 0.9)
        self.assertEqual(sorted((h.cx, h.cy) for h in hits), sorted((x + 30, y + 30) for x, y in spots))
        self.assertTrue(all(h.score >= 0.9 for h in hits))

    def test_other_image_not_found(self):
        orange, blue = make_mark(40, (0, 140, 255)), make_mark(40, (255, 0, 0))
        screen = canvas_with([(orange, (50, 50))])
        self.assertEqual(matcher.find_all(screen, blue, 0.9), [])
        self.assertGreater(matcher.best_score(screen, orange), 0.99)

    def test_template_bigger_than_screen(self):
        self.assertEqual(matcher.find_all(np.zeros((10, 10, 3), np.uint8), make_mark(20, (0, 0, 0)), 0.5), [])


class OrderTest(unittest.TestCase):
    def test_rows_then_left_to_right(self):
        # 같은 줄(높이의 절반 이내로 어긋남)은 왼쪽부터, 줄은 위에서부터
        hs = [Hit(300, 105, 40, 40, 1, 0), Hit(100, 100, 40, 40, 1, 0), Hit(50, 200, 40, 40, 1, 0),
              Hit(200, 118, 40, 40, 1, 0), Hit(10, 260, 40, 40, 1, 0)]
        self.assertEqual([(h.cx, h.cy) for h in matcher.order_hits(hs)],
                         [(100, 100), (200, 118), (300, 105), (50, 200), (10, 260)])

    def test_empty(self):
        self.assertEqual(matcher.order_hits([]), [])


if __name__ == "__main__":
    unittest.main()
