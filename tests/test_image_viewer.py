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
