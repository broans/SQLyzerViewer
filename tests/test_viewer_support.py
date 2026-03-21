import unittest
from pathlib import Path

from sqlyzerviewer.signatures import page
from sqlyzerviewer.sqlite_files import get_related_files


class ViewerSupportTests(unittest.TestCase):
    def test_blob_serial_type_uses_blob_converter(self):
        self.assertEqual(page._get_serial_type_convert(12), "blob")

    def test_related_files_excludes_journal(self):
        files = get_related_files(Path("/tmp/nonexistent.db"))
        self.assertNotIn("journal", files)


if __name__ == "__main__":
    unittest.main()
