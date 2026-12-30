import unittest

from epr import HTMLtoLines, cell_width


class PreformattedTests(unittest.TestCase):
    def lines(self, html, width=55):
        parser = HTMLtoLines()
        parser.feed("<pre>" + html + "</pre>")
        parser.close()
        return parser.get_lines(width)[0]

    def test_indented_inline_code_and_blank_lines(self):
        lines = self.lines("\n    <b>first</b>\n\n  next\n")
        self.assertEqual(lines[0], "       first")
        self.assertEqual(lines[1].strip(), "")
        self.assertEqual(lines[2], "     next")

    def test_wrapped_wide_code_preserves_all_characters(self):
        text = "中文" * 24
        lines = self.lines(text, 18)
        self.assertEqual("".join(line.strip() for line in lines), text)
        self.assertTrue(all(cell_width(line) <= 18 for line in lines))
