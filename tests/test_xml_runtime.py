import sys
import unittest
from unittest.mock import patch

import epr


class XMLRuntimeTests(unittest.TestCase):
    def test_parser_error_preserves_loader_details_for_reader_and_dump(self):
        def missing():
            try:
                raise ImportError("missing symbol _XML_SetAllocTrackerActivationThreshold")
            except ImportError:
                raise ImportError("No module named expat")

        for args in (["epr", __file__], ["epr", "-d", __file__]):
            with patch.object(sys, "argv", args), patch.object(epr, "loadstate"), \
                    patch.object(epr.ET, "XMLParser", side_effect=missing), \
                    self.assertRaises(SystemExit) as result:
                epr.main()
            message = str(result.exception)
            self.assertIn(sys.executable, message)
            self.assertIn("pyexpat", message)
            self.assertIn("_XML_SetAllocTrackerActivationThreshold", message)
