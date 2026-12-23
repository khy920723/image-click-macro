"""감시 반복의 '같은 자리'·'위치 고정' 규칙 시험(클릭하지 않고 거르는 부분만)."""
import unittest

import numpy as np

from image_click_macro.backend.matcher import Hit
from image_click_macro.backend.runner import Runner, Target

IMG = np.zeros((10, 10, 3), np.uint8)


def runner(*targets):
    return Runner((0, 0, 100, 100), list(targets), 0, 0, 1, 0, False)


def hit(x, y, index=0):
    return Hit(x, y, 10, 10, 1.0, index)


class SameSpotTest(unittest.TestCase):
    def test_limit_per_spot(self):
        r = runner(Target("a", IMG, 0.9, same_spot_clicks=2))
        counts = [len(r._filter_spots([hit(50, 50)])) for _ in range(4)]
        self.assertEqual(counts, [1, 1, 0, 0])          # 같은 자리는 2번까지

    def test_unlimited(self):
        r = runner(Target("a", IMG, 0.9, same_spot_clicks=0))
        self.assertEqual([len(r._filter_spots([hit(50, 50)])) for _ in range(3)], [1, 1, 1])

    def test_reappear_counts_again(self):
        r = runner(Target("a", IMG, 0.9, same_spot_clicks=1))
        self.assertEqual(len(r._filter_spots([hit(50, 50)])), 1)
        self.assertEqual(len(r._filter_spots([hit(50, 50)])), 0)
        self.assertEqual(len(r._filter_spots([])), 0)    # 사라짐 → 기록 지움
        self.assertEqual(len(r._filter_spots([hit(50, 50)])), 1)

    def test_small_jitter_is_same_spot(self):
        r = runner(Target("a", IMG, 0.9, same_spot_clicks=1))
        r._filter_spots([hit(50, 50)])
        self.assertEqual(len(r._filter_spots([hit(53, 48)])), 0)   # 크기 절반 안쪽으로 흔들림

    def test_images_counted_separately(self):
        r = runner(Target("a", IMG, 0.9, same_spot_clicks=1), Target("b", IMG, 0.9, same_spot_clicks=1))
        r._filter_spots([hit(50, 50, 0)])
        self.assertEqual(len(r._filter_spots([hit(50, 50, 0), hit(50, 50, 1)])), 1)

    def test_fixed_mode_overrides_same_spot(self):
        r = runner(Target("a", IMG, 0.9, same_spot_clicks=0, fixed_mode="count", fixed_clicks=5))
        self.assertEqual([len(r._filter_spots([hit(50, 50)])) for _ in range(3)], [1, 0, 0])

    def test_unclicked_is_given_back(self):
        r = runner(Target("a", IMG, 0.9, same_spot_clicks=1))
        todo = r._filter_spots([hit(10, 10), hit(80, 80)])
        r._undo_unclicked(todo, todo[:1])                 # 둘째는 못 누름(연타·멈춤으로 끊김)
        self.assertEqual([(h.cx, h.cy) for h in r._filter_spots([hit(10, 10), hit(80, 80)])], [(80, 80)])


if __name__ == "__main__":
    unittest.main()
