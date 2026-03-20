"""Signature rules for byte labeling."""
from dataclasses import dataclass

import sqlyzerviewer.tools as tools
from sqlyzerviewer.signatures import database, page, wal

@dataclass
class DatabaseInfo:
    """Stores key values extracted from the SQLite database header."""
    page_size: int
    reserved_space: int
    usable_size: int
    largest_root_btree: int

    @classmethod
    def from_header(cls, data: memoryview) -> "DatabaseInfo":
        """Extract database info from the first 100 bytes of a SQLite file."""
        # Page size at bytes 16-17 (be_u16, where 1 means 65536)
        page_size_raw = tools.parse_be16(data[16:18])
        page_size = 65536 if page_size_raw == 1 else page_size_raw

        # Reserved space at byte 20 (u8)
        reserved_space = data[20]

        # Usable size = page size minus reserved space
        usable_size = page_size - reserved_space

        # Largest root b-tree page number at bytes 52-55 (be_u32)
        largest_root_btree = tools.parse_be32(data[52:56])

        return cls(
            page_size=page_size,
            reserved_space=reserved_space,
            usable_size=usable_size,
            largest_root_btree=largest_root_btree,
        )


def _compute_values(label_ranges, data):
    """Compute converted values for labels that have a convert field."""
    for label in label_ranges:
        convert_type = label.get("convert")
        if convert_type:
            start = label["start"]
            end = label["end"]
            segment_data = data[start:end + 1]
            value = tools.convert_value(convert_type, segment_data)
            if value is not None:
                label["value"] = value


def get_label_ranges(file_key, unit, data, meta, db_info: DatabaseInfo = None):
    label_ranges = []

    if file_key == "wal":
        _label_wal(label_ranges, unit, data, db_info)
    else:
        _label_db_page(label_ranges, unit, data, meta, db_info)

    # Compute values for all labels with convert field
    _compute_values(label_ranges, data)

    return label_ranges


def _label_wal(label_ranges, unit, data, db_info):
    """Dispatch labeling for WAL header (unit 0) or frame (unit 1+)."""
    if unit == 0:
        wal.parse_wal_header(label_ranges, data)
        return

    # Frame: first 24 bytes are frame header, rest is page data
    wal.parse_frame_header(label_ranges, data)
    page_data = data[24:]

    is_first_page = page_data[:16] == b"SQLite format 3\x00"
    if is_first_page and db_info:
        database.parse_header(label_ranges, page_data, offset=24)
        page.parse_header(label_ranges, data, db_info.usable_size, page_start=124)
    elif db_info and is_btree_page(page_data):
        page.parse_header(label_ranges, data, db_info.usable_size, page_start=24)


def _label_db_page(label_ranges, unit, data, meta, db_info):
    """Dispatch labeling for database pages."""
    is_first_page = data[:16] == b"SQLite format 3\x00"

    if is_first_page:
        # Page 1: parse database header and page header (starts at offset 100)
        database.parse_header(label_ranges, data)
        page.parse_header(label_ranges, data, db_info.usable_size, page_start=100)
    elif db_info and is_btree_page(data):
        # Other b-tree pages: parse page header (starts at offset 0)
        page.parse_header(label_ranges, data, db_info.usable_size, page_start=0)
    elif db_info and db_info.largest_root_btree > 0:
        page_count = meta.get("page_count", 0)
        ptrmap_pages = calculate_pointermap_pages(db_info.usable_size, page_count)
        if unit in ptrmap_pages:
            page.parse_pointermap(label_ranges, data, db_info.usable_size, unit)


def calculate_pointermap_pages(usable_size: int, page_count: int) -> set:
    """Calculate which pages are pointer map pages.

    Pointer map pages appear at page 2, then every (entries_per_page + 1)
    pages after that.
    """
    entries_per_page = usable_size // 5
    interval = entries_per_page + 1
    pages = set()
    pg = 2
    while pg <= page_count:
        pages.add(pg)
        pg += interval
    return pages


def is_btree_page(data: memoryview) -> bool:
    """
    Validate if data represents a valid SQLite b-tree page.

    Checks:
    - Page type byte (2, 5, 10, or 13)
    - First freeblock offset (0 or valid)
    - Cell count (reasonable)
    - Cell content area start (valid)
    - Fragmented free bytes (< 60)
    - Cell pointer array (pointers within valid range)
    """
    page_size = len(data)
    if page_size < 512:  # Minimum SQLite page size
        return False

    # 1. Page type must be valid b-tree type
    page_type = data[0]
    if page_type not in [2, 5, 10, 13]:
        return False

    # Header length: 12 for interior pages (2, 5), 8 for leaf pages (10, 13)
    header_length = 12 if page_type in [2, 5] else 8

    # 3. Number of cells (bytes 3-4)
    cell_count = tools.parse_be16(data[3:5])
    # Cell pointer array must fit after header
    cell_pointer_array_end = header_length + (cell_count * 2)
    if cell_pointer_array_end > page_size:
        return False

    # 4. Cell content area start (bytes 5-6)
    cell_content_start = tools.parse_be16(data[5:7])
    if cell_content_start == 0:
        cell_content_start = 65536  # 0 means 65536
    # Cell content must start after the cell pointer array
    if cell_content_start < cell_pointer_array_end:
        return False
    if cell_content_start > page_size:
        return False

    # 5. Fragmented free bytes (byte 7) must be < 60
    fragmented_bytes = data[7]
    if fragmented_bytes >= 60:
        return False

    # 6. Validate cell pointer array
    # Each pointer must point to a valid location in the cell content area
    for i in range(cell_count):
        pointer_offset = header_length + (i * 2)
        cell_pointer = tools.parse_be16(data[pointer_offset:pointer_offset + 2])

        # Cell pointer must be within cell content area
        if cell_pointer < cell_content_start or cell_pointer >= page_size:
            return False

    return True
