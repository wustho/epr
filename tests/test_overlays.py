import curses
import unittest
from unittest.mock import Mock, patch

import epr


class OverlayTests(unittest.TestCase):
    def setUp(self):
        self.screen = Mock()
        self.screen.getmaxyx.return_value = (12, 22)
        self.window, self.pad = Mock(), Mock()
        self.pad.getbkgd.return_value = 0
        for name, value in (("newwin", self.window), ("newpad", self.pad)):
            target = patch.object(curses, name, return_value=value)
            target.start()
            self.addCleanup(target.stop)

    def test_empty_contents(self):
        self.assertIsNone(epr.toc(self.screen, [], 0))
        curses.newpad.assert_not_called()

    def test_wide_titles_and_navigation(self):
        self.window.getch.side_effect = [ord("G"), 10]
        self.assertEqual(epr.toc(self.screen, ["中文" * 20] * 12, 0), 11)
        self.window.addstr.assert_any_call(1, 2, "Contents")
        for args, kwargs in self.pad.addstr.call_args_list:
            self.assertLessEqual(epr.cell_width(args[2]), 15)
        self.assertEqual(self.pad.refresh.call_args[0][0], 8)

    def test_help_wraps_and_scrolls_within_the_border(self):
        self.window.getch.side_effect = [ord("G"), ord("q")]
        epr.help(self.screen)
        lines = [args[2] for args, kwargs in self.pad.addstr.call_args_list]
        self.assertTrue(all(epr.cell_width(line) <= 15 for line in lines))
        self.assertEqual(self.pad.refresh.call_args[0], (len(lines) - 4, 0, 5, 3, 8, 18))
