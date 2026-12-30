import unittest

from epr import HTMLtoLines


class TestHTMLtoLines(unittest.TestCase):
    def test_character_references_are_decoded_once(self):
        for tag in ("p", "pre"):
            with self.subTest(tag=tag):
                parser = HTMLtoLines()
                parser.feed(f"<{tag}>A &amp; B: &amp;lt; and &amp;#65;</{tag}>")
                parser.close()
                self.assertEqual(parser.get_lines()[0], "A & B: &lt; and &#65;")
