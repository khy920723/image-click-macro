"""화면 모습 값 시험: 밝기 고르기와 글자 대비(4.5:1 이상). 창은 띄우지 않는다."""
import unittest
from unittest import mock

from image_click_macro.frontend import theme


class ThemeTest(unittest.TestCase):
    def test_resolve_follows_windows_only_when_auto(self):
        with mock.patch.object(theme, "system_prefers_dark", return_value=True):
            self.assertEqual(theme.resolve("auto"), "dark")
            self.assertEqual(theme.resolve("light"), "light")
        with mock.patch.object(theme, "system_prefers_dark", return_value=False):
            self.assertEqual(theme.resolve("auto"), "light")
            self.assertEqual(theme.resolve("dark"), "dark")

    def test_text_contrast(self):
        for pal in theme.PALETTES.values():
            pairs = [(c, pal.bg) for c in (pal.text, pal.sub, pal.accent, pal.warn, pal.off)]
            pairs += [(fg, bg) for bg, fg in pal.chips.values()]
            for fg, bg in pairs:
                with self.subTest(theme=pal.name, fg=fg, bg=bg):
                    self.assertGreaterEqual(theme.contrast(fg, bg), 4.5)

    def test_every_status_has_icon_and_color(self):
        for pal in theme.PALETTES.values():
            self.assertEqual(set(pal.chips), set(theme.STATUS_ICONS))


if __name__ == "__main__":
    unittest.main()
