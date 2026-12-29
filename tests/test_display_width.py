import curses
import textwrap
import unittest
from unittest.mock import Mock, patch

import epr


class DisplayWidthTests(unittest.TestCase):
    def lines(self, html, width):
        parser = epr.HTMLtoLines()
        parser.feed(html)
        parser.close()
        return parser.get_lines(width)[0]

    def test_chinese_does_not_overwrite_next_row(self):
        text = "第一行。第二行。第三行。"
        for width in (8, 9):
            with self.subTest(width=width):
                lines = self.lines("<p>" + text + "</p>", width)
                self.assertEqual([s for s in lines if s], ["第一行。", "第二行。", "第三行。"])

    def test_mixed_text_and_combining_mark(self):
        lines = self.lines("<p>中文abcde\u0301世界</p>", 8)
        self.assertEqual([s for s in lines if s], ["中文abcd", "e\u0301世界"])

    def test_indentation_and_centered_heading(self):
        self.assertEqual(self.lines("<h2>中文</h2>", 12)[0], "    中文")
        self.assertEqual(self.lines("<li>中文测试样例</li>", 11)[:2], [" - 中文测试", "   样例"])
        self.assertEqual(self.lines("<q>中文测试样例</q>", 11)[:2], ["   中文测试", "   样例"])
        self.assertEqual(self.lines("<pre>中文测试样例</pre>", 14)[:2], ["   中文测试", "   样例"])

    def test_repeated_list_lines_get_one_bullet(self):
        lines = self.lines("<li>中文中文</li>", 7)
        self.assertEqual(lines[:2], [" - 中文", "   中文"])

    def test_indentation_in_mixed_preformatted_line(self):
        lines = self.lines("<pre>start\n   二行\nend</pre>", 18)
        self.assertEqual(lines[:3], ["   start", "      二行", "   end"])

    def test_latin_wrapping_unchanged(self):
        for text in ("a quick brown fox", "one-two-three-four", "fête au café"):
            lines = self.lines("<p>" + text + "</p>", 8)
            self.assertEqual([s for s in lines if s], textwrap.wrap(text, 8))

    def test_search_highlight_uses_cells(self):
        screen, pad = Mock(), Mock()
        screen.getmaxyx.return_value = 20, 80
        pad.getbkgd.return_value = 0
        pad.getch.return_value = ord("q")
        with patch.object(epr, "SEARCHPATTERN", "/书A"):
            epr.searching(screen, pad, ["中文书A"], 12, 0, 0, 1)
        pad.chgat.assert_any_call(0, 4, 3, curses.A_REVERSE)

    def test_width_limited_prefix_stops_before_a_wide_character(self):
        self.assertEqual(epr.fit_cells("A中文xy", 4), "A中")
        self.assertEqual(epr.fit_cells("e\u0301书", 1), "e\u0301")
