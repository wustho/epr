import io
import json
import os
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import epr


class ReadingStateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        state = patch.multiple(epr, STATE={}, STATEFILE=os.path.join(self.root, "history"))
        state.start()
        self.addCleanup(state.stop)

    def book(self, filename, chapter="First edition", reverse=False):
        path = os.path.join(self.root, filename)
        entries = [("book.opf", "<title>Example</title>"), ("text.html", chapter)]
        with zipfile.ZipFile(path, "w") as archive:
            for name, content in (reversed(entries) if reverse else entries):
                archive.writestr(name, content)
        return path

    def open_state(self, path):
        with zipfile.ZipFile(path) as archive:
            book = SimpleNamespace(path=path, file=archive)
            return epr.restore_state(book)

    def read(self, path):
        self.open_state(path)
        epr.savestate(path, 3, 74, 24, 0.25)

    def test_download_with_new_name_after_restart(self):
        first = self.book("random1.epub")
        self.read(first)
        os.remove(first)
        with open(epr.STATEFILE) as f:
            epr.STATE = json.load(f)
        second = self.book("random2.epub", reverse=True)
        saved = self.open_state(second)
        self.assertEqual((saved["index"], saved["width"], saved["pos"], saved["pctg"]),
                         ("3", "74", "24", "0.25"))
        self.assertEqual(list(epr.STATE), [second])

    def test_same_title_different_edition(self):
        first = self.book("first.epub")
        self.read(first)
        other = self.book("other.epub", chapter="Other edition")
        self.assertNotIn("pos", self.open_state(other))
        self.assertEqual(self.open_state(first)["pos"], "24")

    def test_new_content_at_same_path(self):
        original = self.book("download.epub")
        self.read(original)
        self.book("download.epub", chapter="Revised")
        self.assertNotIn("pos", self.open_state(original))

    def test_existing_history_without_id(self):
        old = self.book("old.epub")
        epr.STATE[old] = {"pos": "91", "lastread": "1"}
        self.assertEqual(self.open_state(old)["pos"], "91")
        self.assertEqual(self.open_state(self.book("copy.epub"))["pos"], "91")

    def test_missing_paths_are_hidden_but_can_still_resume(self):
        old = self.book("gone.epub")
        self.read(old)
        os.remove(old)
        other = self.book("other.epub", chapter="Other")
        self.read(other)
        out = io.StringIO()
        with patch.object(epr, "loadstate"), patch("sys.argv", ["epr", "-r"]), \
                redirect_stdout(out), self.assertRaises(SystemExit):
            epr.main()
        self.assertNotIn(old, out.getvalue())
        self.assertIn("1* " + other, out.getvalue())
        with patch.object(epr, "loadstate"), patch("sys.argv", ["epr", "1"]), \
                patch("shutil.get_terminal_size", return_value=(80, 24)), \
                patch("curses.wrapper") as wrapper:
            epr.main()
        wrapper.assert_called_once_with(epr.preread, other)
        self.assertEqual(self.open_state(self.book("back.epub"))["pos"], "24")

    def test_readers_saving_in_either_order_keep_both_books(self):
        first = self.book("one.epub")
        second = self.book("two.epub", chapter="Different book")
        for a, b in ((first, second), (second, first)):
            with self.subTest(first_to_close=a):
                # Both readers opened their book before either one saved.
                with patch.object(epr, "STATE", {}):
                    self.open_state(b)
                    with patch.object(epr, "STATE", {}):
                        self.read(a)
                    epr.savestate(b, 1, 50, 8, 0.1)
                with open(epr.STATEFILE) as f:
                    saved = json.load(f)
                self.assertEqual(saved[a]["pos"], "24")
                self.assertEqual(saved[b]["pos"], "8")
                self.assertEqual(saved[a]["lastread"], "0")
                self.assertEqual(saved[b]["lastread"], "1")
                os.remove(epr.STATEFILE)

    def test_stale_reader_does_not_restore_an_old_position_or_path(self):
        first = self.book("first.epub")
        second = self.book("second.epub", chapter="Different book")
        self.read(first)
        self.read(second)
        with open(epr.STATEFILE) as f:
            stale = json.load(f)
        renamed = os.path.join(self.root, "moved.epub")
        os.rename(first, renamed)
        self.open_state(renamed)
        epr.savestate(renamed, 5, 68, 61, 0.75)
        with patch.object(epr, "STATE", stale):
            epr.savestate(second, 2, 60, 33, 0.5)
        with open(epr.STATEFILE) as f:
            saved = json.load(f)
        self.assertEqual(set(saved), {renamed, second})
        self.assertEqual(saved[renamed]["pos"], "61")
        self.assertEqual(saved[second]["pos"], "33")

    def test_failed_write_leaves_previous_history_intact(self):
        path = self.book("one.epub")
        self.read(path)
        before = set(os.listdir(self.root))
        with patch.object(json, "dump", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                epr.savestate(path, 1, 70, 99, 0.8)
        with open(epr.STATEFILE) as f:
            self.assertEqual(json.load(f)[path]["pos"], "24")
        self.assertEqual(set(os.listdir(self.root)), before)
