import curses
import unittest
from unittest.mock import Mock, patch

import epr


class RegexPromptTests(unittest.TestCase):
    def enter(self, keys, cols=40):
        screen = Mock()
        screen.getmaxyx.return_value = 12, cols
        self.prompt = Mock()
        self.prompt.get_wch.side_effect = keys
        with patch.object(epr, "SEARCHPATTERN", None), \
                patch.object(curses, "newwin", return_value=self.prompt), \
                patch.object(curses, "echo"), patch.object(curses, "curs_set") as cursor:
            # An empty section advances to the next chapter with the pattern intact.
            result = epr.searching(screen, Mock(), [], cols - 2, 2, 0, 2)
            cursor.assert_called_with(0)
            return result, epr.SEARCHPATTERN

    def test_insert_and_backspace_in_middle(self):
        for backspace in ("\b", "\x7f", curses.KEY_BACKSPACE):
            with self.subTest(backspace=backspace):
                keys = ["a", "x", "d", curses.KEY_LEFT, backspace,
                        "b", curses.KEY_RIGHT, curses.KEY_LEFT, "c", "\n"]
                self.assertEqual(self.enter(keys), ((None, 1), "/abcd"))

    def test_boundaries_and_non_text_keys(self):
        keys = [curses.KEY_LEFT, curses.KEY_RIGHT, curses.KEY_BACKSPACE,
                "a", curses.KEY_RIGHT, curses.KEY_UP, curses.KEY_LEFT,
                curses.KEY_LEFT, "\b", "^", curses.KEY_END, "$", "\n"]
        self.assertEqual(self.enter(keys)[1], "/^a$")

    def test_character_and_key_with_same_numeric_code(self):
        self.assertEqual(self.enter(["Ą", "书", curses.KEY_LEFT, ".", "\n"])[1], "/Ą.书")

    def test_long_input_scrolls_back_to_edit_beginning(self):
        keys = list("123456789") + [curses.KEY_LEFT] * 9 + ["a", "\n"]
        self.assertEqual(self.enter(keys, 12)[1], "/a123456789")
        self.prompt.move.assert_any_call(0, 7)
        for args, kwargs in self.prompt.move.call_args_list:
            self.assertLess(args[1], 12)

    def test_wide_character_at_cursor_is_visible(self):
        stat = Mock()
        epr.draw_regex(stat, 12, "abcdef书xy", 6)
        stat.addstr.assert_called_with(0, 7, "ef书")
        stat.move.assert_called_with(0, 9)

    def test_delete_at_home_and_enter(self):
        keys = ["a", "b", curses.KEY_HOME, curses.KEY_DC, curses.KEY_ENTER]
        self.assertEqual(self.enter(keys)[1], "/b")

    def test_cancel_empty_or_resize(self):
        self.assertEqual(self.enter(["x", "\x1b"]), ((None, 2), None))
        self.assertEqual(self.enter(["\n"]), ((None, 2), None))
        self.assertEqual(self.enter(["x", curses.KEY_RESIZE]),
                         ((curses.KEY_RESIZE, None), None))
