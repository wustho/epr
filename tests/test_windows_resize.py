import curses
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import epr


class WindowsResizeTests(unittest.TestCase):
    def setUp(self):
        self.screen = Mock()
        self.screen.getmaxyx.return_value = (24, 80)
        self.pad = Mock()
        self.book = SimpleNamespace(file=Mock(), path="book.epub",
                                    contents=["text"], toc_entries=["chapter"])
        self.book.file.open.return_value.read.return_value = b"<p>text</p>"

    def test_page_down_uses_the_new_height(self):
        def resize(rows, cols):
            # PDCurses reads the console size only when passed two zeros.
            self.screen.getmaxyx.return_value = (rows or 21, cols or 80)

        self.pad.getch.side_effect = [curses.KEY_RESIZE, curses.KEY_NPAGE, ord("q")]
        lines = ["line {}".format(i) for i in range(70)]
        with patch.object(epr.sys, "platform", "win32"), \
                patch.object(curses, "resize_term", side_effect=resize), \
                patch.object(curses, "newpad", return_value=self.pad), \
                patch.object(epr.HTMLtoLines, "get_lines", return_value=(lines, [])), \
                patch.object(epr, "savestate") as save:
            args = epr.reader(self.screen, self.book, 0, 40, 0, None)
            with self.assertRaises(SystemExit):
                epr.reader(self.screen, self.book, *args)

        self.assertEqual(save.call_args[0][3], 21)
        self.pad.addstr.assert_any_call(0, 0, "line 21")

    def test_already_resized_console_still_reflows(self):
        self.screen.getmaxyx.side_effect = [(24, 80), (21, 36)]
        self.pad.getch.return_value = curses.KEY_RESIZE
        with patch.object(epr.sys, "platform", "win32"), \
                patch.object(curses, "resize_term", side_effect=curses.error), \
                patch.object(curses, "newpad", return_value=self.pad), \
                patch.object(epr, "savestate"):
            args = epr.reader(self.screen, self.book, 0, 40, 0, None)
        self.assertEqual(args, (0, 32, 0, 0))
