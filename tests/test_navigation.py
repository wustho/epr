import os
import tempfile
import unittest
import zipfile

import epr


class NavigationTests(unittest.TestCase):
    def read(self, points, version="2.0", package="OPS/book.opf", prefix="", missing=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "test.epub")
        if version == "2.0":
            toc_attr = 'media-type="application/x-dtbncx+xml"'
            nav = ('<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/">'
                   '<navMap>' + (points or "") + '</navMap></ncx>')
        else:
            toc_attr = 'properties="nav"'
            nav = ('<html xmlns="http://www.w3.org/1999/xhtml" '
                   'xmlns:epub="http://www.idpf.org/2007/ops"><body>'
                   '<nav epub:type="toc">' + points + '</nav></body></html>')
        container = ('<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                     '<rootfiles><rootfile full-path="' + package + '"/></rootfiles></container>')
        if points is None:
            toc_attr = ""
        opf = f"""<package xmlns="http://www.idpf.org/2007/opf" version="{version}">
            <manifest>
                <item id="nav" href="{prefix}Nav/index.xml" {toc_attr}/>
                <item id="a" href="{prefix}Text/cover.xhtml"/>
                <item id="b" href="{prefix}Text/Part%20[1]%23a.xhtml"/>
            </manifest>
            <spine><itemref idref="a"/><itemref idref="b"/></spine>
        </package>"""
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("META-INF/container.xml", container)
            z.writestr(package, opf)
            if not missing:
                z.writestr("OPS/Nav/index.xml", nav)
            z.writestr("OPS/Text/cover.xhtml", "cover")
            z.writestr("OPS/Text/Part [1]#a.xhtml", "body")
        book = epr.Epub(path)
        self.addCleanup(book.file.close)
        book.initialize()
        self.assertEqual([book.file.read(p) for p in book.contents], [b"cover", b"body"])
        return book.toc_entries

    def test_no_navigation_item_keeps_the_spine(self):
        self.assertEqual(self.read(None), ["-", "-"])

    def test_missing_navigation_file_keeps_the_spine(self):
        self.assertEqual(self.read("", missing=True), ["-", "-"])

    def test_malformed_navigation_file_keeps_the_spine(self):
        self.assertEqual(self.read("<a>", "3.0"), ["-", "-"])

    def test_missing_ncx_text_keeps_chapter(self):
        points = '<navPoint><navLabel/><content src="../Text/cover.xhtml"/></navPoint>'
        self.assertEqual(self.read(points), ["-", "-"])

    def test_missing_target_and_empty_label_do_not_hide_later_label(self):
        points = """
            <navPoint><navLabel><text>Group</text></navLabel></navPoint>
            <navPoint><navLabel><text/></navLabel><content src="../Text/cover.xhtml"/></navPoint>
            <navPoint><navLabel><text>Cover</text></navLabel>
              <content src="../Text/cover.xhtml#first"/></navPoint>
        """
        self.assertEqual(self.read(points), ["Cover", "-"])

    def test_parent_paths_are_relative_to_the_referring_file(self):
        points = ('<navPoint><navLabel><text>Cover</text></navLabel>'
                  '<content src="../Text/cover.xhtml"/></navPoint>')
        self.assertEqual(self.read(points, package="OPS/Meta/book.opf", prefix="../"),
                         ["Cover", "-"])

    def test_epub3_matches_literal_member_names_and_first_label(self):
        points = """
            <a>Untargeted</a>
            <a href="https://example.org/OPS/Text/cover.xhtml">External</a>
            <a href="https://[invalid">Invalid</a>
            <a href="../Text/coverXxhtml">Does not match</a>
            <a href="../Text/cover.xhtml#start">Cover</a>
            <a href="../Text/cover.xhtml#end">End of cover</a>
            <a href="../Text/Part%20[1]%23a.xhtml#here">Part <span>One</span></a>
        """
        self.assertEqual(self.read(points, "3.0"), ["Cover", "Part One"])
