import curses
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import epr


class MarginTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        state = patch.multiple(epr, STATE={"book": {}}, SEARCHPATTERN=None,
                               STATEFILE=os.path.join(folder.name, "history"))
        state.start()
        self.addCleanup(state.stop)
        self.screen, self.pad = Mock(), Mock()
        self.screen.getmaxyx.return_value = (16, 80)
        self.pad.getbkgd.return_value = 0
        self.ebook = SimpleNamespace(path="book", contents=["one"], file=Mock(), toc_entries=[])
        self.ebook.file.open.return_value.read.return_value = b"<p>Line</p>" * 60

    def run_keys(self, keys, start=0):
        self.pad.getch.side_effect = [ord(key) for key in keys]
        with patch.object(curses, "newpad", return_value=self.pad):
            return epr.reader(self.screen, self.ebook, 0, 40, start, None)

    def test_count_preserves_line_and_persists_on_quit(self):
        self.assertEqual(self.run_keys("3M", 15), (0, 40, 15, None))
        with self.assertRaises(SystemExit):
            self.run_keys(" q", 15)
        with open(epr.STATEFILE) as f:
            saved = json.load(f)["book"]
        self.assertEqual(int(saved["margin"]), 3)
        self.assertEqual(int(saved["pos"]), 25)
        self.assertEqual(self.pad.refresh.call_args[0][2:], (3, 20, 12, 60))

    def test_toggle_and_reset(self):
        for keys, expected in (("M", 1), ("M", 0), ("4M", 4), ("0M", 0)):
            self.run_keys(keys)
            self.assertEqual(int(epr.STATE["book"]["margin"]), expected)

    def test_default_uses_full_screen(self):
        with self.assertRaises(SystemExit):
            self.run_keys(" q")
        self.assertEqual(self.pad.refresh.call_args[0][2:], (0, 20, 15, 60))
        self.assertEqual(epr.STATE["book"]["pos"], "16")

    def test_temporary_clamping_does_not_lose_setting(self):
        self.run_keys("10M")
        with self.assertRaises(SystemExit):
            self.run_keys("q")
        self.assertEqual(self.pad.refresh.call_args[0][2:], (6, 20, 9, 60))
        self.screen.getmaxyx.return_value = (30, 80)
        with self.assertRaises(SystemExit):
            self.run_keys("q")
        self.assertEqual(self.pad.refresh.call_args[0][2:], (10, 20, 19, 60))

    def test_search_keeps_match_inside_visible_rows(self):
        self.run_keys("2M")
        epr.SEARCHPATTERN = "/Line"
        with self.assertRaises(SystemExit):
            self.run_keys("nnnnnnqq")
        self.screen.derwin.assert_called_with(12, 80, 2, 0)
        self.assertGreater(int(epr.STATE["book"]["pos"]), 0)
