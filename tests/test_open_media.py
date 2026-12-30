import os
import unittest
from unittest.mock import Mock, patch

import epr


class OpenMediaTest(unittest.TestCase):
    def setUp(self):
        self.screen = Mock()
        self.screen.getch.return_value = ord("j")
        self.book = Mock()
        self.book.file.read.return_value = b"image data"

    @patch("epr.sys.platform", "win32")
    @patch("epr.os.startfile", create=True)
    @patch("epr.subprocess.call")
    @patch.dict(os.environ, {"EPR_IMAGE_VIEWER": ""})
    def test_windows_opens_image_and_waits_for_key(self, command, startfile):
        def check_file(path):
            with open(path, "rb") as image:
                self.assertEqual(image.read(), b"image data")

        startfile.side_effect = check_file
        with patch.object(epr, "VWR", None):
            epr.find_media_viewer()
            key = epr.open_media(self.screen, self.book, "images/book cover.PNG")
        command.assert_not_called()
        startfile.assert_called_once()
        self.assertEqual(key, ord("j"))
        self.assertFalse(os.path.exists(startfile.call_args[0][0]))

    @patch("epr.sys.platform", "win32")
    @patch("epr.os.startfile", create=True)
    @patch("epr.subprocess.call")
    def test_explicit_viewer_takes_precedence(self, command, startfile):
        with patch.object(epr, "VWR", ["viewer", "--fit"]):
            self.assertEqual(epr.open_media(self.screen, self.book, "cover.png"), ord("j"))
        startfile.assert_not_called()
        self.assertEqual(command.call_args[0][0][:-1], ["viewer", "--fit"])

    @patch("epr.sys.platform", "win32")
    @patch("epr.os.startfile", create=True, side_effect=OSError)
    def test_missing_association_returns_to_reader(self, startfile):
        self.assertEqual(epr.open_media(self.screen, self.book, "cover.jpg"), 0)
        self.screen.getch.assert_not_called()
        self.assertFalse(os.path.exists(startfile.call_args[0][0]))

    @patch("epr.sys.platform", "win32")
    @patch("epr.os.startfile", create=True)
    def test_windows_ignores_non_images(self, startfile):
        self.assertEqual(epr.open_media(self.screen, self.book, "book.txt"), 0)
        startfile.assert_not_called()
        self.book.file.read.assert_not_called()

    @patch.dict(os.environ, {"EPR_IMAGE_VIEWER": ""})
    @patch("epr.sys.platform", "darwin")
    @patch("epr.subprocess.call")
    def test_external_viewer_still_gets_path(self, command):
        with patch.object(epr, "VWR", None):
            epr.find_media_viewer()
            self.assertEqual(epr.open_media(self.screen, self.book, "cover.jpg"), ord("j"))
        viewer, path = command.call_args[0][0]
        self.assertEqual(viewer, "open")
        self.assertFalse(os.path.exists(path))

    @patch("epr.atexit.register")
    @patch("epr.os.remove", side_effect=[PermissionError(), None])
    def test_locked_image_cleanup_retried_on_exit(self, remove, register):
        epr._remove_image("cover.png")
        callback, path, retry = register.call_args[0]
        callback(path, retry)
        self.assertEqual(remove.call_count, 2)
        register.assert_called_once()
