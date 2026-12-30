import curses
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import epr


class ChapterPadTests(unittest.TestCase):
    def setUp(self):
        self.screen = Mock()
        self.screen.getmaxyx.return_value = 12, 80
        self.pad = Mock()
        self.pad.getbkgd.return_value = 0
        self.book = SimpleNamespace(file=Mock(), path="book.epub",
                                    contents=["text"], toc_entries=["chapter"])

    def read(self, lines, keys, start=0):
        self.pad.getch.side_effect = [ord(key) for key in keys]
        with patch.object(epr, "SEARCHPATTERN", None), \
                patch.object(epr.HTMLtoLines, "get_lines", return_value=(lines, [])), \
                patch.object(curses, "newpad", side_effect=self.newpad), \
                patch.object(epr, "savestate") as save, self.assertRaises(SystemExit):
            epr.reader(self.screen, self.book, 0, 40, start, None)
        return save.call_args[0][3]

    def newpad(self, rows, cols):
        self.assertGreater(rows, 0)
        self.assertLessEqual(rows, 12)
        return self.pad

    def test_end_of_oversized_chapter_is_reachable(self):
        lines = ["line"] * 40000 + ["last paragraph", ""]
        self.assertEqual(self.read(lines, "Gq"), len(lines) - 12)
        self.pad.addstr.assert_any_call(10, 0, "last paragraph")
        self.assertLess(self.pad.addstr.call_count, 50)

    def test_scroll_past_pad_limit(self):
        lines = ["text"] * 40000 + [""]
        lines[32768] = "beyond"
        self.assertEqual(self.read(lines, "jq", start=32767), 32768)
        self.pad.addstr.assert_any_call(0, 0, "beyond")

    def test_empty_section(self):
        self.assertEqual(self.read([], "q"), 0)

    def test_image_marker_and_end_of_short_chapter(self):
        self.assertEqual(self.read(["[IMG:0]", ""], "q"), 0)
        self.pad.addstr.assert_any_call(0, 17, "[IMG:0]", curses.A_REVERSE)
        self.pad.addstr.assert_any_call(1, 13, "     End --> ", curses.A_REVERSE)

    def test_page_down_keeps_absolute_position(self):
        self.assertEqual(self.read(["line"] * 40, " q", start=12), 24)

    def test_down_after_partial_page_advances_to_the_next_chapter(self):
        self.book.contents.append("next")
        self.pad.getch.side_effect = [curses.KEY_NPAGE] * 3 + [curses.KEY_DOWN, ord("q")]
        lines = ["line"] * 41 + [""]
        with patch.object(epr.HTMLtoLines, "get_lines", return_value=(lines, [])), \
                patch.object(curses, "newpad", side_effect=self.newpad), \
                patch.object(epr, "savestate") as save:
            self.assertEqual(epr.reader(self.screen, self.book, 0, 40, 0, None),
                             (1, 40, 0, None))
            save.assert_not_called()

    def test_down_after_partial_page_at_book_end_does_not_jump_back(self):
        keys = [chr(curses.KEY_NPAGE)] * 3 + [chr(curses.KEY_DOWN), "q"]
        self.assertEqual(self.read(["line"] * 41 + [""], keys), 36)

    def test_down_at_end_of_short_section_advances(self):
        self.book.contents = ["text", "next"]
        self.book.toc_entries = ["chapter", "next"]
        for lines in ([], [""], ["abc", ""], ["[IMG:0]", ""], ["text"] * 12):
            with self.subTest(length=len(lines)):
                self.pad.getch.side_effect = [curses.KEY_DOWN, ord("q")]
                with patch.object(epr, "SEARCHPATTERN", None), \
                        patch.object(epr.HTMLtoLines, "get_lines", return_value=(lines, [])), \
                        patch.object(curses, "newpad", side_effect=self.newpad), \
                        patch.object(epr, "savestate") as save:
                    result = epr.reader(self.screen, self.book, 0, 40, 0, None)
                    self.assertEqual(result, (1, 40, 0, None))
                    save.assert_not_called()

    def test_down_before_end_of_longer_section_stays_in_chapter(self):
        self.book.contents = ["text", "next"]
        self.book.toc_entries = ["chapter", "next"]
        self.assertEqual(self.read(["text"] * 13, [chr(curses.KEY_DOWN), "q"]), 1)

    def test_no_negative_offset_in_short_chapter(self):
        self.assertEqual(self.read(["chapter", ""], [chr(curses.KEY_DOWN), "q"]), 0)

    def test_search_beyond_first_screen_highlights_relative_row(self):
        lines = ["text"] * 40000 + ["find me", ""]
        self.pad.getch.return_value = ord("q")
        with patch.object(epr, "SEARCHPATTERN", "/find"):
            _, top = epr.searching(self.screen, self.pad, lines, 40, 0, 0, 1)
        self.assertTrue(0 <= 40000 - top < 11)
        self.pad.chgat.assert_any_call(40000 - top, 0, 4, curses.A_REVERSE)
        self.pad.addstr.assert_any_call(40000 - top, 0, "find me")
