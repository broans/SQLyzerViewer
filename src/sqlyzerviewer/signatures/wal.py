
def parse_wal_header(label_ranges: list, data: memoryview):
    """Label the 32-byte WAL file header."""
    header_type = "WAL header"
    # Same warm palette as database header
    palette = [
        "dbh-1",
        "dbh-2",
        "dbh-3",
        "dbh-4",
        "dbh-5",
        "dbh-6",
        "dbh-7",
        "dbh-8",
    ]
    ranges = [
        {
            "start": 0,
            "end": 3,
            "targets": ["hex"],
            "title": "Magic number (0x377F0682=BE, 0x377F0683=LE)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 4,
            "end": 7,
            "targets": ["hex"],
            "title": "File format version (3007000)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 8,
            "end": 11,
            "targets": ["hex"],
            "title": "Database page size",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 12,
            "end": 15,
            "targets": ["hex"],
            "title": "Checkpoint sequence number",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 16,
            "end": 19,
            "targets": ["hex"],
            "title": "Salt-1 (random salt copied from db header)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 20,
            "end": 23,
            "targets": ["hex"],
            "title": "Salt-2 (random salt copied from db header)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 24,
            "end": 27,
            "targets": ["hex"],
            "title": "Checksum-1 (first part of checksum)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 28,
            "end": 31,
            "targets": ["hex"],
            "title": "Checksum-2 (second part of checksum)",
            "type": header_type,
            "convert": "be_u32",
        },
    ]
    for idx, item in enumerate(ranges):
        item["classes"] = [palette[idx % len(palette)]]
    label_ranges.extend(ranges)
    label_ranges.append({
        "start": 0,
        "end": 31,
        "classes": ["header-border"],
        "targets": ["hex"],
        "title": "WAL header",
        "type": header_type,
        "border": True,
    })


def parse_frame_header(label_ranges: list, data: memoryview):
    """Label the 24-byte frame header at the start of frame data."""
    header_type = "Frame header"
    palette = [
        "hdr-1",
        "hdr-2",
        "hdr-3",
        "hdr-4",
        "hdr-5",
        "hdr-6",
    ]
    ranges = [
        {
            "start": 0,
            "end": 3,
            "targets": ["hex"],
            "title": "Page number",
            "type": header_type,
            "convert": "be_u32",
            "is_pointer": True,
        },
        {
            "start": 4,
            "end": 7,
            "targets": ["hex"],
            "title": "Size of database in pages after commit (0 if not a commit frame)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 8,
            "end": 11,
            "targets": ["hex"],
            "title": "Salt-1 (copied from WAL header)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 12,
            "end": 15,
            "targets": ["hex"],
            "title": "Salt-2 (copied from WAL header)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 16,
            "end": 19,
            "targets": ["hex"],
            "title": "Checksum-1 (cumulative checksum)",
            "type": header_type,
            "convert": "be_u32",
        },
        {
            "start": 20,
            "end": 23,
            "targets": ["hex"],
            "title": "Checksum-2 (cumulative checksum)",
            "type": header_type,
            "convert": "be_u32",
        },
    ]
    for idx, item in enumerate(ranges):
        classes = [palette[idx % len(palette)]]
        if item.get("is_pointer"):
            classes.append("pointer-text")
        item["classes"] = classes
    label_ranges.extend(ranges)
    label_ranges.append({
        "start": 0,
        "end": 23,
        "classes": ["header-border"],
        "targets": ["hex"],
        "title": "Frame header",
        "type": header_type,
        "border": True,
    })
