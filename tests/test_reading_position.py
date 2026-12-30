import curses
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import epr


class ReadingPositionTests(unittest.TestCase):
    def read(self, width, top, keys="iq", chapters=2, total=42):
        screen, pad = Mock(), Mock()
        screen.getmaxyx.return_value = 12, width + 4
        pad.getch.side_effect = map(ord, keys)
        book = SimpleNamespace(file=Mock(), path="book.epub",
                               contents=["one"] * (chapters - 1) + ["two"], toc_entries=[])
        lines = ["line"] * (total - 1) + [""]
        with patch.object(curses, "newpad", return_value=pad), \
                patch.object(epr.HTMLtoLines, "get_lines", return_value=(lines, [])), \
                patch.object(epr, "savestate") as save, self.assertRaises(SystemExit):
            epr.reader(screen, book, chapters - 1, width, top, None)
        book.file.open.assert_called_once_with("two")
        return pad, save.call_args[0][3]

    def test_position_keeps_the_current_line(self):
        pad, top = self.read(40, 12)
        self.assertEqual(top, 12)
        pad.addnstr.assert_called_once_with(
            11, 0, "Chapter 2/2, lines 13-24/42".ljust(40), 40, curses.A_REVERSE)

    def test_range_stops_at_the_end_of_the_chapter(self):
        pad, top = self.read(40, 36)
        self.assertEqual(top, 36)
        pad.addnstr.assert_called_once()
        self.assertEqual(pad.addnstr.call_args[0][2].strip(), "Chapter 2/2, lines 37-42/42")

    def test_narrow_display_does_not_consume_the_next_key(self):
        pad, top = self.read(18, 12, "i q")
        self.assertEqual(top, 24)
        pad.addnstr.assert_called_once()
        self.assertEqual(pad.addnstr.call_args[0][2].strip(), "2/2 L13/42")

    def test_narrow_position_does_not_truncate_large_numbers(self):
        for chapters, total, expected in (
                (100, 12348, "C100 L12337/12348"),
                (1000, 123468, "L123457/123468")):
            with self.subTest(chapters=chapters, total=total):
                pad, top = self.read(18, total - 12, chapters=chapters, total=total)
                self.assertEqual(top, total - 12)
                self.assertEqual(pad.addnstr.call_args[0][2].strip(), expected)
