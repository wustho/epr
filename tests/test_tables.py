import unittest
import unicodedata

import epr


TABLE = """<table>
  <tr><th>City</th><th>Contact</th><th>Country</th></tr>
  <tr><td>New York</td><td>Jo <em>Jones</em></td><td>USA</td></tr>
  <tr><td>Paris</td><td>A &amp; B</td><td>France</td></tr>
</table>"""


def parse(html, width):
    parser = epr.HTMLtoLines()
    parser.feed(html)
    parser.close()
    if width:
        lines, images = parser.get_lines(width)
        return [line for line in lines if line.strip()]
    return "\n".join(parser.get_lines())


class TableTests(unittest.TestCase):
    def test_preserves_rows_and_aligns_columns(self):
        lines = parse("<p>before</p>" + TABLE + "<p>after</p>", 52)
        self.assertEqual(lines[0], "before")
        self.assertEqual(lines[-1], "after")
        self.assertEqual(lines[1].split(), ["City", "|", "Contact", "|", "Country"])
        self.assertIn("-+-", lines[2])
        self.assertEqual([value.strip() for value in lines[3].split("|")],
                         ["New York", "Jo Jones", "USA"])
        self.assertIn("A & B", lines[4])
        self.assertEqual(lines[3].index("|"), lines[4].index("|"))

    def test_raw_dump_preserves_table_structure(self):
        dump = parse(TABLE, 0)
        self.assertIn("New York | Jo Jones | USA", dump)
        self.assertIn("Paris | A & B | France", dump)

    def test_empty_and_uneven_cells(self):
        lines = parse("<table><tr><td>A</td><td></td><td>C</td></tr>"
                      "<tr><td>D</td></tr></table>", 30)
        self.assertEqual(len(lines), 2)
        self.assertEqual([c.strip() for c in lines[0].split("|")], ["A", "", "C"])
        self.assertTrue(lines[1].startswith("D"))

    def test_narrow_table_keeps_all_data(self):
        html = "<table><tr>" + "".join("<td>value%d</td>" % i for i in range(8)) + "</tr></table>"
        lines = parse(html, 18)
        self.assertTrue(all(len(line) <= 18 for line in lines))
        for i in range(8):
            self.assertIn("value%d" % i, "\n".join(lines))

    def test_row_headers_do_not_hide_the_first_record(self):
        html = ("<table><tr><th>One</th><td>A</td><td>B</td><td>C</td></tr>"
                "<tr><th>Two</th><td>D</td><td>E</td><td>F</td></tr></table>")
        self.assertEqual(parse(html, 18)[:4], ["One", "A", "B", "C"])

    def test_short_records_keep_trailing_column_labels(self):
        html = ("<table><tr><th>A</th><th>B</th><th>C</th><th>D</th></tr>"
                "<tr><td>value</td></tr></table>")
        self.assertIn("D", " ".join(parse(html, 18)))

    def test_narrow_records_repeat_headers(self):
        html = ("<table><tr><th>A</th><th>B</th><th>C</th><th>D</th></tr>"
                "<tr><td>one</td><td>two</td><td>three</td><td>four</td></tr></table>")
        self.assertEqual(parse(html, 18)[:4], ["A | one", "B | two", "C | three", "D | four"])

    def test_image_and_hidden_text_in_cell(self):
        parser = epr.HTMLtoLines()
        parser.feed('<table><tr><td>Text<script>bad</script></td>'
                    '<td><img src="pic%201.png"/></td></tr></table>')
        parser.close()
        lines, images = parser.get_lines(40)
        self.assertIn("Text | [IMG:0]", lines)
        self.assertEqual(images, ["pic 1.png"])

    def test_column_alignment_uses_the_readers_display_width(self):
        html = ("<table><tr><td>A\u200bB</td><td>1</td></tr>"
                "<tr><td>中文</td><td>2</td></tr></table>")
        lines = parse(html, 20)
        self.assertEqual([epr.cell_width(line.partition("|")[0]) for line in lines],
                         [5, 5])

    def test_long_value_and_wide_characters_fit(self):
        html = ("<table><tr><td>上海北京广州成都</td><td>0123456789abcdefghij</td></tr>"
                "<tr><td>杭州</td><td>OK</td></tr></table>")
        lines = parse(html, 19)
        for line in lines:
            self.assertLessEqual(sum(2 if unicodedata.east_asian_width(c) in "WF" else 1
                                     for c in line), 19)
        self.assertEqual("".join(line.split("|")[0].strip() for line in lines),
                         "上海北京广州成都杭州")
        self.assertEqual("".join(line.split("|")[1].strip() for line in lines),
                         "0123456789abcdefghijOK")

    def test_list_items_do_not_run_together_in_a_cell(self):
        html = ("<table><tr><td>Menu<ul><li>Black <em>tea</em></li><li>Coffee</li></ul>"
                "today</td><td><dl><dt>Size</dt><dd>Large</dd></dl></td></tr></table>")
        expected = "Menu Black tea Coffee today | Size Large"
        self.assertEqual(parse(html, 60), [expected])
        self.assertIn(expected, parse(html, 0))

    def test_blocks_breaks_and_caption(self):
        html = ("<table><caption>Data</caption><tr><td><p>one</p><p>two</p></td>"
                "<td>three<br/>four</td></tr></table>")
        self.assertEqual(parse(html, 40), ["Data", "one two | three four"])

    def test_multiple_tables_and_nested_content(self):
        html = ("<table><tr><td>outer<table><tr><td>inner</td></tr></table>"
                "last</td></tr></table><p>next</p>" + TABLE)
        lines = parse(html, 52)
        self.assertEqual(lines[:2], ["outer inner last", "next"])
        self.assertIn("France", lines[-1])
