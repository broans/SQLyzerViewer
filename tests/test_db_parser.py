import tempfile
import unittest
from pathlib import Path

from sqlyzerviewer.parsers import db


class DbParserTests(unittest.TestCase):
    def _write_db_file(self, header: bytes, extra: bytes = b"") -> Path:
        tmp = tempfile.NamedTemporaryFile(delete=False)
        try:
            tmp.write(header)
            if extra:
                tmp.write(extra)
            tmp.flush()
            return Path(tmp.name)
        finally:
            tmp.close()

    def test_read_header_rejects_invalid_magic(self):
        header = bytearray(100)
        header[16:18] = (4096).to_bytes(2, "big")
        path = self._write_db_file(bytes(header))
        try:
            with self.assertRaises(ValueError):
                db.read_header(path)
        finally:
            path.unlink(missing_ok=True)

    def test_read_header_rejects_invalid_page_size(self):
        header = bytearray(100)
        header[:16] = b"SQLite format 3\x00"
        header[16:18] = (0).to_bytes(2, "big")
        path = self._write_db_file(bytes(header))
        try:
            with self.assertRaises(ValueError):
                db.read_header(path)
        finally:
            path.unlink(missing_ok=True)

    def test_get_page_count_rejects_partial_file(self):
        header = bytearray(100)
        header[:16] = b"SQLite format 3\x00"
        header[16:18] = (1024).to_bytes(2, "big")
        path = self._write_db_file(bytes(header), b"x" * 100)
        try:
            with self.assertRaises(ValueError):
                db.get_page_count(path, 1024)
        finally:
            path.unlink(missing_ok=True)

    def test_read_header_maps_65536_page_size(self):
        header = bytearray(100)
        header[:16] = b"SQLite format 3\x00"
        header[16:18] = (1).to_bytes(2, "big")
        path = self._write_db_file(bytes(header), b"\x00" * 65536)
        try:
            page_size, _ = db.read_header(path)
            self.assertEqual(page_size, 65536)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
