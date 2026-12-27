"""설정 저장·불러오기 시험(임시 폴더를 %LOCALAPPDATA% 로 쓴다)."""
import json
import os
import tempfile
import unittest

from image_click_macro.backend import config


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self.old
        self.tmp.cleanup()

    def write(self, raw):
        os.makedirs(config.data_dir(), exist_ok=True)
        with open(config.settings_path(), "w", encoding="utf-8") as f:
            json.dump(raw, f)

    def test_defaults_when_missing(self):
        s = config.load()
        self.assertEqual(s.speed_preset, "custom")
        self.assertEqual(s.images, [])

    def test_round_trip(self):
        s = config.load()
        s.images.append(config.ImageEntry(file="a.png", name="가", threshold=0.7, fixed_mode="max", fixed_seconds=2.5))
        config.save(s)
        e = config.load().images[0]
        self.assertEqual((e.name, e.threshold, e.fixed_mode, e.fixed_seconds), ("가", 0.7, "max", 2.5))

    def test_legacy_same_spot_moves_into_images(self):
        # v0.1.2~0.1.3: 같은 자리 클릭 횟수가 전체에 하나였다 → 이미지마다로 옮긴다
        self.write({"same_spot_clicks": 3, "images": [{"file": "a.png", "name": "a"},
                                                      {"file": "b.png", "name": "b", "same_spot_clicks": 0}]})
        a, b = config.load().images
        self.assertEqual((a.same_spot_clicks, b.same_spot_clicks), (3, 0))

    def test_legacy_fixed_once_becomes_count_1(self):
        self.write({"images": [{"file": "a.png", "name": "a", "fixed_mode": "once"}]})
        e = config.load().images[0]
        self.assertEqual((e.fixed_mode, e.fixed_clicks), ("count", 1))

    def test_preset_overrides_numbers(self):
        self.write({"speed_preset": "light", "interval_ms": 1, "gap_ms": 1, "hold_ms": 1, "move_wait_ms": 1})
        s = config.load()
        for k, v in config.PRESETS["light"].items():
            self.assertEqual(getattr(s, k), v)

    def test_theme_defaults_to_auto_for_old_and_unknown(self):
        self.write({"region": [1, 2, 3, 4]})          # theme 키가 없는 옛 설정
        self.assertEqual(config.load().theme, "auto")
        self.write({"theme": "blue"})
        self.assertEqual(config.load().theme, "auto")

    def test_theme_round_trip(self):
        s = config.load()
        s.theme = "dark"
        config.save(s)
        self.assertEqual(config.load().theme, "dark")

    def test_unknown_preset_becomes_custom(self):
        self.write({"speed_preset": "turbo", "interval_ms": 77})
        s = config.load()
        self.assertEqual((s.speed_preset, s.interval_ms), ("custom", 77))

    def test_every_preset_keeps_click_hold(self):
        # 게임이 클릭을 놓치지 않도록 누르고 있는 시간은 30ms 아래로 내리지 않는다
        for name, p in config.PRESETS.items():
            self.assertGreaterEqual(p["hold_ms"], 30, name)


if __name__ == "__main__":
    unittest.main()
