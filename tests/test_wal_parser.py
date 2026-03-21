import struct
import tempfile
import unittest
from pathlib import Path

from sqlyzerviewer.parsers import wal


def build_wal_header(*, magic=0x377F0682, version=3007000, page_size=4096, checkpoint_seq=0):
    return struct.pack(">IIIIIIII", magic, version, page_size, checkpoint_seq, 1, 2, 3, 4)


class WalParserTests(unittest.TestCase):
    def _write_wal_file(self, data: bytes) -> Path:
        tmp = tempfile.NamedTemporaryFile(delete=False)
        try:
            tmp.write(data)
            tmp.flush()
            return Path(tmp.name)
        finally:
            tmp.close()

    def test_read_header_rejects_invalid_magic(self):
        data = build_wal_header(magic=0x11111111)
        path = self._write_wal_file(data)
        try:
            with self.assertRaises(ValueError):
                wal.read_header(path)
        finally:
            path.unlink(missing_ok=True)

    def test_read_header_maps_65536_page_size(self):
        data = build_wal_header(page_size=1)
        path = self._write_wal_file(data)
        try:
            header = wal.read_header(path)
            self.assertEqual(header["page_size"], 65536)
        finally:
            path.unlink(missing_ok=True)

    def test_get_frame_count_rejects_partial_frame(self):
        page_size = 1024
        frame_size = 24 + page_size
        payload = b"A" * (frame_size + 10)
        path = self._write_wal_file(build_wal_header(page_size=page_size) + payload)
        try:
            with self.assertRaises(ValueError):
                wal.get_frame_count(path, page_size)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
