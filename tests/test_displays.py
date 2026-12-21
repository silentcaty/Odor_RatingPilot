"""All monitor lists are synthetic. No Qt application or display is opened."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from displays import psychopy_screen


def monitor(name):
    return SimpleNamespace(get_device_name=lambda: name)


class DisplayTests(unittest.TestCase):
    def test_qt_and_psychopy_can_disagree_on_monitor_order(self):
        screens = [monitor(r"\\.\DISPLAY2"), monitor(r"\\.\DISPLAY1")]
        display = SimpleNamespace(get_screens=lambda: screens)
        canvas = SimpleNamespace(get_display=lambda: display)
        with patch.dict(sys.modules, {"pyglet.canvas": canvas}):
            self.assertEqual(psychopy_screen(0, r"\\.\DISPLAY1"), 1)
            self.assertEqual(psychopy_screen(1, "display2"), 0)
            screens.reverse()
            self.assertEqual(psychopy_screen(0, r"\\.\DISPLAY1"), 0)

    def test_explicit_pyglet_index_is_checked_without_device_names(self):
        with patch("displays._screens", return_value=[object(), object()]):
            self.assertEqual(psychopy_screen(0), 0)
            self.assertEqual(psychopy_screen(1), 1)
            for invalid in (-1, 2, 10, True, 1.0, "1", None):
                with self.subTest(index=invalid), self.assertRaises(ValueError):
                    psychopy_screen(invalid)

    def test_no_ambiguous_or_stale_name_falls_back_to_an_index(self):
        unreadable = SimpleNamespace(get_device_name=Mock(side_effect=OSError("unplugged")))
        for screens in ([monitor("DISPLAY10"), monitor("DISPLAY2")],
                        [monitor("DISPLAY1"), monitor(r"\\.\display1")],
                        [object(), unreadable], [monitor("DISPLAY2")]):
            with self.subTest(screens=screens), patch("displays._screens", return_value=screens):
                with self.assertRaisesRegex(ValueError, "重新选择"):
                    psychopy_screen(0, r"\\.\DISPLAY1")

    def test_no_display_is_never_valid(self):
        with patch("displays._screens", return_value=[]):
            for name in ("", "DISPLAY1"):
                with self.assertRaisesRegex(ValueError, "未找到可用屏幕"):
                    psychopy_screen(0, name)


if __name__ == "__main__":
    unittest.main()
