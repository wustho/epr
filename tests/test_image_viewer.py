import os
import sys
import unittest
from unittest.mock import Mock, patch

import epr


class ImageViewerTests(unittest.TestCase):
    def setUp(self):
        self.original = epr.VWR
        self.addCleanup(setattr, epr, "VWR", self.original)

    def select(self, value, available, platform="linux"):
        with patch.dict(os.environ, {"EPR_IMAGE_VIEWER": value}), \
                patch.object(sys, "platform", platform), \
                patch.object(epr.shutil, "which", side_effect=available.get):
            epr.find_media_viewer()
        return epr.VWR

    def test_override_has_priority_on_each_platform(self):
        for platform in ("linux", "darwin", "win32"):
            with self.subTest(platform=platform):
                command = '"my viewer" --title "Book cover"'
                available = {"my viewer": "/bin/my viewer", "feh": "/bin/feh"}
                self.assertEqual(self.select(command, available, platform),
                                 ["my viewer", "--title", "Book cover"])

    def test_arguments_and_image_path_are_separate(self):
        self.select('viewer --title "a & b"', {"viewer": "/bin/viewer"})
        book, screen = Mock(), Mock()
        book.file.read.return_value = b"png"
        with patch("epr.subprocess.call") as call:
            epr.open_media(screen, book, "images/book cover.png")
        args, kwargs = call.call_args
        self.assertEqual(args[0][:-1], ["viewer", "--title", "a & b"])
        self.assertTrue(args[0][-1].endswith(".png"))
        self.assertFalse(kwargs.get("shell", False))

    def test_fallback_and_repeated_detection(self):
        self.select("viewer", {"viewer": "/bin/viewer"})
        for setting in ("", "   ", "missing --fit", '"unterminated'):
            with self.subTest(setting=setting):
                self.assertEqual(self.select(setting, {"gio": "/bin/gio"}), ["gio", "open"])
        self.assertIsNone(self.select("missing", {}))
        self.assertEqual(self.select("", {}, "darwin"), ["open"])

    def test_gio_needs_exactly_one_subcommand(self):
        for setting in ("gio", "gio open"):
            self.assertEqual(self.select(setting, {"gio": "/bin/gio"}), ["gio", "open"])

    def test_imgcat_uses_terminal_and_consumes_dismiss_key(self):
        self.select('"/tools/my apps/imgcat" --height 80%',
                    {"/tools/my apps/imgcat": "/tools/my apps/imgcat"}, "darwin")
        book, pad, preview = Mock(), Mock(), Mock()
        book.file.read.return_value = b"png"
        preview.getch.return_value = ord("q")

        def display(argv, **kwargs):
            preview.refresh.assert_called_once_with()
            self.assertIsNone(kwargs.get("stdout"))
            self.assertEqual(argv[:-1], ["/tools/my apps/imgcat", "--height", "80%"])
            with open(argv[-1], "rb") as image:
                self.assertEqual(image.read(), b"png")
            return 0

        with patch("epr.curses.newwin", return_value=preview), \
                patch("epr.subprocess.call", side_effect=display) as call:
            self.assertEqual(epr.open_media(pad, book, "art/img.png"), 0)
        preview.getch.assert_called_once_with()
        pad.getch.assert_not_called()
        self.assertFalse(os.path.exists(call.call_args[0][0][-1]))

    def test_external_viewer_launch_error_does_not_wait(self):
        self.select("viewer", {"viewer": "/bin/viewer"})
        book, pad = Mock(), Mock()
        book.file.read.return_value = b"png"
        with patch("epr.subprocess.call", side_effect=FileNotFoundError) as call:
            self.assertEqual(epr.open_media(pad, book, "art.png"), 0)
        pad.getch.assert_not_called()
        self.assertFalse(os.path.exists(call.call_args[0][0][-1]))

    def test_imgcat_launch_error_returns_to_reader_and_cleans_up(self):
        self.select("imgcat", {"imgcat": "/bin/imgcat"})
        book, preview = Mock(), Mock()
        book.file.read.return_value = b"png"
        for error in (FileNotFoundError(), PermissionError()):
            with self.subTest(error=type(error).__name__), \
                    patch("epr.curses.newwin", return_value=preview), \
                    patch("epr.subprocess.call", side_effect=error) as call:
                self.assertEqual(epr.open_media(Mock(), book, "art.png"), 0)
                preview.getch.assert_not_called()
                self.assertFalse(os.path.exists(call.call_args[0][0][-1]))

    def test_imgcat_does_not_wait_on_failure_and_forwards_resize(self):
        self.select("imgcat", {"imgcat": "/bin/imgcat"})
        book, preview = Mock(), Mock()
        book.file.read.return_value = b"png"
        preview.getch.return_value = epr.curses.KEY_RESIZE
        with patch("epr.curses.newwin", return_value=preview), \
                patch("epr.subprocess.call", side_effect=[1, 0]):
            self.assertEqual(epr.open_media(Mock(), book, "art.png"), 0)
            preview.getch.assert_not_called()
            self.assertEqual(epr.open_media(Mock(), book, "art.png"), epr.curses.KEY_RESIZE)
