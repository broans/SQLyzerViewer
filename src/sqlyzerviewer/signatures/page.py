from typing import Tuple

from sqlyzerviewer import tools


def calc_local_payload(page_type: int, payload_length: int, usable_size: int) -> Tuple[int, bool]:
    """
    Calculate local payload length and determine if overflow exists.

    SQLite uses different formulas for table leaf pages vs index pages.
    When a payload is too large, it spills to overflow pages.

    Args:
        page_type: B-tree page type (2=index interior, 5=table interior,
                   10=index leaf, 13=table leaf)
        payload_length: Total payload size in bytes (P)
        usable_size: Usable page size in bytes (U), typically page_size - reserved_space

    Returns:
        Tuple of (local_payload_length, has_overflow)
    """
    U = usable_size
    P = payload_length

    # Calculate X (max local payload) based on page type
    if page_type == 13:
        # Table B-tree leaf page
        X = U - 35
    elif page_type in (2, 10):
        # Index B-tree pages (interior or leaf)
        X = ((U - 12) * 64 // 255) - 23
    elif page_type == 5:
        # Table B-tree interior page (no payload, only child pointers and keys)
        # Interior table pages store only the rowid, not payload
        return payload_length, False
    else:
        # Unknown page type, assume all local
        return payload_length, False

    # If payload fits entirely on page
    if P <= X:
        return P, False

    # Calculate M (min local payload) - same for all page types
    M = ((U - 12) * 32 // 255) - 23

    # Calculate K (actual local payload when overflow exists)
    K = M + ((P - M) % (U - 4))

    # Local payload is K if it fits, otherwise use minimum M
    if K <= X:
        return K, True
    else:
        return M, True


_PTRMAP_TYPES = {
    0: "not used",
    1: "root page",
    2: "freelist page",
    3: "overflow (first)",
    4: "overflow (cont)",
    5: "b-tree child",
}


def parse_pointermap(label_ranges: list, data: memoryview, usable_size: int, page_number: int):
    """Parse a pointer map page into labeled 5-byte entries.

    Each entry is 1 byte type + 4 byte parent page number (big-endian).
    """
    entries_per_page = usable_size // 5
    section_type = "Pointer map"
    palette = [
        "ptr-1",
        "ptr-2",
    ]

    # Calculate which database page the first entry in this ptrmap page describes.
    # Pointer map page at position 2 describes pages 3..N+2,
    # subsequent ptrmap pages describe the pages after themselves.
    interval = entries_per_page + 1
    # Which ptrmap page is this? (0-indexed)
    ptrmap_index = (page_number - 2) // interval
    first_described_page = 2 + ptrmap_index * interval + 1

    for i in range(entries_per_page):
        described_page = first_described_page + i
        offset = i * 5

        # Don't go beyond actual data
        if offset + 5 > len(data):
            break

        entry_type = data[offset]
        type_name = _PTRMAP_TYPES.get(entry_type, f"unknown ({entry_type})")
        color = palette[i % len(palette)]

        # Type byte
        label_ranges.append({
            "start": offset,
            "end": offset,
            "targets": ["hex"],
            "title": f"Page {described_page}: {type_name}",
            "type": section_type,
            "convert": "u8",
            "classes": [color],
        })

        # Parent page number (4 bytes big-endian)
        label_ranges.append({
            "start": offset + 1,
            "end": offset + 4,
            "targets": ["hex"],
            "title": f"Page {described_page}: parent page",
            "type": section_type,
            "convert": "be_u32",
            "classes": [color, "pointer-text"],
        })

        # Border around entry
        label_ranges.append({
            "start": offset,
            "end": offset + 4,
            "classes": ["header-border"],
            "targets": ["hex"],
            "title": f"Pointer map entry for page {described_page}",
            "type": section_type,
            "border": True,
        })


def parse_header(label_ranges: list, data: memoryview, usable_size: int, page_start: int = 0):
    page_type = data[page_start]
    header_length = 12 if page_type in [5, 2] else 8
    header_type = "Page header"
    # Blues/Purples for page header (structural metadata)
    palette = [
        "hdr-1",  # Powder Blue
        "hdr-2",  # Ice Blue
        "hdr-3",  # Cool Gray Blue
        "hdr-4",  # Lavender Mist
        "hdr-5",  # Periwinkle
        "hdr-6",  # Mauve Mist
    ]
    ranges = [
        {
            "start": page_start,
            "end": page_start,
            "targets": ["hex"],
            "title": "Page type (b-tree page type)",
            "type": header_type,
            "convert": "u8",
        },
        {
            "start": page_start + 1,
            "end": page_start + 2,
            "targets": ["hex"],
            "title": "First freeblock offset",
            "type": header_type,
            "convert": "be_u16",
            "is_pointer": True,  # Mark as pointer for blue text
        },
        {
            "start": page_start + 3,
            "end": page_start + 4,
            "targets": ["hex"],
            "title": "Number of cells on page",
            "type": header_type,
            "convert": "be_u16",
        },
        {
            "start": page_start + 5,
            "end": page_start + 6,
            "targets": ["hex"],
            "title": "Start of cell content area",
            "type": header_type,
            "convert": "be_u16",
        },
        {
            "start": page_start + 7,
            "end": page_start + 7,
            "targets": ["hex"],
            "title": "Number of fragmented free bytes",
            "type": header_type,
            "convert": "u8",
        },
    ]
    if header_length == 12:
        ranges.append(
            {
                "start": page_start + 8,
                "end": page_start + 11,
                "targets": ["hex"],
                "title": "Right-most pointer",
                "type": header_type,
                "convert": "be_u32",
                "is_pointer": True,  # Mark as pointer for blue text
            }
        )
    for idx, item in enumerate(ranges):
        classes = [palette[idx % len(palette)]]
        if item.get("is_pointer"):
            classes.append("pointer-text")
        item["classes"] = classes
    label_ranges.extend(ranges)
    label_ranges.append(
        {
            "start": page_start,
            "end": page_start + header_length - 1,
            "classes": ["header-border"],
            "targets": ["hex"],
            "title": "Page header",
            "type": header_type,
            "border": True,
        }
    )

    cell_count = tools.parse_be16(data[page_start + 3: page_start + 5])
    cell_pointers = _parse_cell_pointer_array(
        label_ranges,
        data,
        page_start + header_length,
        cell_count,
    )

    # Parse freeblock chain
    first_freeblock = tools.parse_be16(data[page_start + 1: page_start + 3])
    if first_freeblock > 0:
        _parse_freeblock_chain(label_ranges, data, first_freeblock, len(data))

    for pointer in cell_pointers:
        if page_type == 13:
            _parse_table_leaf_record(label_ranges, data, pointer, usable_size)
        elif page_type == 5:
            _parse_interior_table(label_ranges, data, pointer, usable_size)
        elif page_type == 10:
            _parse_table_index(label_ranges, data, pointer, usable_size)
        elif page_type == 2:
            _parse_interior_index(label_ranges, data, pointer, usable_size)

def _parse_freeblock_chain(label_ranges: list, data: memoryview, first_offset: int, page_size: int):
    """
    Walk the freeblock chain and label each freeblock's components.

    Freeblock structure:
    - Bytes 0-1: Offset to next freeblock (0 if last)
    - Bytes 2-3: Size of this freeblock (including 4-byte header)
    - Bytes 4+: Unallocated space
    """
    section_type = "Freeblock"
    current_offset = first_offset
    freeblock_num = 1
    visited = set()  # Prevent infinite loops

    while 0 < current_offset < page_size - 4:
        if current_offset in visited:
            break  # Circular reference, stop
        visited.add(current_offset)

        # Read freeblock header
        next_offset = tools.parse_be16(data[current_offset: current_offset + 2])
        freeblock_size = tools.parse_be16(data[current_offset + 2: current_offset + 4])

        # Validate freeblock size
        if freeblock_size < 4 or current_offset + freeblock_size > page_size:
            break  # Invalid freeblock, stop

        # Label: Next freeblock pointer (blue text)
        label_ranges.append({
            "start": current_offset,
            "end": current_offset + 1,
            "targets": ["hex"],
            "title": f"Freeblock {freeblock_num}: next pointer",
            "type": section_type,
            "convert": "be_u16",
            "classes": ["freeblock", "pointer-text"],
        })

        # Label: Freeblock size
        label_ranges.append({
            "start": current_offset + 2,
            "end": current_offset + 3,
            "targets": ["hex"],
            "title": f"Freeblock {freeblock_num}: size",
            "type": section_type,
            "convert": "be_u16",
            "classes": ["freeblock"],
        })

        # Label: Unallocated content (red text) - if there's space beyond the header
        if freeblock_size > 4:
            label_ranges.append({
                "start": current_offset + 4,
                "end": current_offset + freeblock_size - 1,
                "targets": ["hex"],
                "title": f"Freeblock {freeblock_num}: unallocated ({freeblock_size - 4} bytes)",
                "type": section_type,
                "classes": ["freeblock", "unallocated-text"],
            })

        # Add border around entire freeblock
        label_ranges.append({
            "start": current_offset,
            "end": current_offset + freeblock_size - 1,
            "classes": ["header-border"],
            "targets": ["hex"],
            "title": f"Freeblock {freeblock_num} ({freeblock_size} bytes)",
            "type": section_type,
            "border": True,
        })

        freeblock_num += 1
        current_offset = next_offset


def _parse_cell_pointer_array(label_ranges: list, data: memoryview, array_start: int, array_length: int):
    cell_pointers = []

    if array_length <= 0:
        return set(cell_pointers)

    section_type = "Cell pointer array"
    # Neutral grays for cell pointers (navigation) with blue text
    palette = [
        "ptr-1",  # Light Gray
        "ptr-2",  # Mid Gray
    ]
    ranges = []
    for idx in range(array_length):
        entry_start = array_start + (idx * 2)

        cell_pointers.append(tools.parse_be16(data[entry_start: entry_start + 2]))
        ranges.append(
            {
                "start": entry_start,
                "end": entry_start + 1,
                "targets": ["hex"],
                "title": f"Cell pointer {idx + 1}",
                "type": section_type,
                "convert": "be_u16",
            }
        )
    for idx, item in enumerate(ranges):
        item["classes"] = [palette[idx % len(palette)], "pointer-text"]
    label_ranges.extend(ranges)
    label_ranges.append(
        {
            "start": array_start,
            "end": array_start + (array_length * 2) - 1,
            "classes": ["header-border"],
            "targets": ["hex"],
            "title": "Cell pointer array",
            "type": section_type,
            "border": True,
        }
    )
    return set(cell_pointers)


def _parse_table_leaf_record(label_ranges: list, data: memoryview, record_start: int, usable_size: int):
    cursor = 0
    section_type = "Table leaf cell"
    # Greens/Yellows for allocated records (data content)
    palette = [
        "rec-1",  # Pistachio
        "rec-2",  # Mint Tint
        "rec-3",  # Pale Lime
        "rec-4",  # Spring Mint
        "rec-5",  # Sunlit Lemon
        "rec-6",  # Meadow Mist
        "rec-7",  # Seafoam
        "rec-8",  # Soft Aqua
    ]
    ranges = []

    # Parse payload length varint
    payload_length, payload_varint_len = tools.varint_to_int(record_start, data)
    ranges.append({
        "start": record_start,
        "end": record_start + payload_varint_len - 1,
        "targets": ["hex"],
        "title": "Payload length",
        "type": section_type,
        "convert": "varint",
    })
    cursor += payload_varint_len

    # Parse rowid varint
    rowid, rowid_varint_len = tools.varint_to_int(record_start + cursor, data)
    ranges.append({
        "start": record_start + cursor,
        "end": record_start + cursor + rowid_varint_len - 1,
        "targets": ["hex"],
        "title": "Row ID",
        "type": section_type,
        "convert": "varint",
    })
    cursor += rowid_varint_len

    # Calculate local payload and check for overflow
    local_payload_length, has_overflow = calc_local_payload(13, payload_length, usable_size)

    # Record payload starts here (header + body)
    payload_start = record_start + cursor

    # Parse header length varint (includes itself in the length)
    header_length, header_varint_len = tools.varint_to_int(record_start + cursor, data)
    ranges.append({
        "start": record_start + cursor,
        "end": record_start + cursor + header_varint_len - 1,
        "targets": ["hex"],
        "title": "Header length",
        "type": section_type,
        "convert": "varint",
    })
    cursor += header_varint_len

    # Parse serial types in the header
    serial_types = []
    header_bytes_read = header_varint_len
    col_idx = 0
    while header_bytes_read < header_length:
        serial_type, serial_varint_len = tools.varint_to_int(record_start + cursor, data)
        serial_types.append(serial_type)
        st_title = f"Serial type col {col_idx} ({_get_serial_type_affinity(serial_type)})"
        if serial_type == 0:
            st_title += " = NULL"
        elif serial_type == 8:
            st_title += " = 0"
        elif serial_type == 9:
            st_title += " = 1"
        ranges.append({
            "start": record_start + cursor,
            "end": record_start + cursor + serial_varint_len - 1,
            "targets": ["hex"],
            "title": st_title,
            "type": section_type,
            "convert": "varint",
        })
        cursor += serial_varint_len
        header_bytes_read += serial_varint_len
        col_idx += 1

    # Parse record body (column values), respecting local payload limit
    payload_bytes_used = cursor - (payload_start - record_start)
    for col_idx, serial_type in enumerate(serial_types):
        value_length = _get_serial_type_length(serial_type)
        if value_length > 0:
            # Check if this value fits in local payload
            bytes_remaining = local_payload_length - payload_bytes_used
            local_value_length = min(value_length, bytes_remaining)
            affinity = _get_serial_type_affinity(serial_type)
            is_partial = local_value_length < value_length

            if local_value_length > 0:
                title = f"Column {col_idx} ({affinity})"
                if is_partial:
                    title += " (partial)"
                ranges.append({
                    "start": record_start + cursor,
                    "end": record_start + cursor + local_value_length - 1,
                    "targets": ["hex"],
                    "title": title,
                    "type": section_type,
                    "convert": _get_serial_type_convert(serial_type) if not is_partial else None,
                })
                cursor += local_value_length
                payload_bytes_used += local_value_length

            # Stop if we've reached the local payload limit
            if payload_bytes_used >= local_payload_length:
                break

    # Apply colors to ranges (before adding overflow which has special color)
    for idx, item in enumerate(ranges):
        item["classes"] = [palette[idx % len(palette)]]
    label_ranges.extend(ranges)

    # Parse overflow page pointer if present (uses special overflow color + blue text)
    if has_overflow:
        overflow_range = {
            "start": record_start + cursor,
            "end": record_start + cursor + 3,
            "targets": ["hex"],
            "title": "Overflow page number",
            "type": section_type,
            "convert": "be_u32",
            "classes": ["overflow", "pointer-text"],  # Orange/Coral background + blue text
        }
        label_ranges.append(overflow_range)
        cursor += 4

    # Add border around entire cell
    label_ranges.append({
        "start": record_start,
        "end": record_start + cursor - 1,
        "classes": ["header-border"],
        "targets": ["hex"],
        "title": "Table leaf cell" + (" (overflow)" if has_overflow else ""),
        "type": section_type,
        "border": True,
    })


def _parse_interior_table(label_ranges: list, data: memoryview, record_start: int, usable_size: int):
    cursor = 0
    section_type = "Table interior cell"
    palette = [
        "rec-1",
        "rec-2",
    ]
    ranges = []

    # 4-byte left child page number
    ranges.append({
        "start": record_start,
        "end": record_start + 3,
        "targets": ["hex"],
        "title": "Left child page number",
        "type": section_type,
        "convert": "be_u32",
    })
    cursor += 4

    # Rowid varint
    rowid, rowid_varint_len = tools.varint_to_int(record_start + cursor, data)
    ranges.append({
        "start": record_start + cursor,
        "end": record_start + cursor + rowid_varint_len - 1,
        "targets": ["hex"],
        "title": "Row ID",
        "type": section_type,
        "convert": "varint",
    })
    cursor += rowid_varint_len

    for idx, item in enumerate(ranges):
        classes = [palette[idx % len(palette)]]
        if idx == 0:
            classes.append("pointer-text")
        item["classes"] = classes
    label_ranges.extend(ranges)

    label_ranges.append({
        "start": record_start,
        "end": record_start + cursor - 1,
        "classes": ["header-border"],
        "targets": ["hex"],
        "title": "Table interior cell",
        "type": section_type,
        "border": True,
    })


def _parse_index_cell(label_ranges: list, data: memoryview, record_start: int, usable_size: int,
                       page_type: int, has_child_pointer: bool):
    """Shared parser for index leaf (type 10) and index interior (type 2) cells."""
    cursor = 0
    section_type = "Index interior cell" if has_child_pointer else "Index leaf cell"
    palette = [
        "rec-1",
        "rec-2",
        "rec-3",
        "rec-4",
        "rec-5",
        "rec-6",
        "rec-7",
        "rec-8",
    ]
    ranges = []

    # 4-byte left child page number (interior only)
    if has_child_pointer:
        ranges.append({
            "start": record_start,
            "end": record_start + 3,
            "targets": ["hex"],
            "title": "Left child page number",
            "type": section_type,
            "convert": "be_u32",
            "is_pointer": True,
        })
        cursor += 4

    # Payload length varint
    payload_length, payload_varint_len = tools.varint_to_int(record_start + cursor, data)
    ranges.append({
        "start": record_start + cursor,
        "end": record_start + cursor + payload_varint_len - 1,
        "targets": ["hex"],
        "title": "Payload length",
        "type": section_type,
        "convert": "varint",
    })
    cursor += payload_varint_len

    # Calculate local payload and check for overflow
    local_payload_length, has_overflow = calc_local_payload(page_type, payload_length, usable_size)

    # Record payload starts here
    payload_start = record_start + cursor

    # Parse header length varint
    header_length, header_varint_len = tools.varint_to_int(record_start + cursor, data)
    ranges.append({
        "start": record_start + cursor,
        "end": record_start + cursor + header_varint_len - 1,
        "targets": ["hex"],
        "title": "Header length",
        "type": section_type,
        "convert": "varint",
    })
    cursor += header_varint_len

    # Parse serial types in the header
    serial_types = []
    header_bytes_read = header_varint_len
    col_idx = 0
    while header_bytes_read < header_length:
        serial_type, serial_varint_len = tools.varint_to_int(record_start + cursor, data)
        serial_types.append(serial_type)
        st_title = f"Serial type col {col_idx} ({_get_serial_type_affinity(serial_type)})"
        if serial_type == 0:
            st_title += " = NULL"
        elif serial_type == 8:
            st_title += " = 0"
        elif serial_type == 9:
            st_title += " = 1"
        ranges.append({
            "start": record_start + cursor,
            "end": record_start + cursor + serial_varint_len - 1,
            "targets": ["hex"],
            "title": st_title,
            "type": section_type,
            "convert": "varint",
        })
        cursor += serial_varint_len
        header_bytes_read += serial_varint_len
        col_idx += 1

    # Parse record body (column values), respecting local payload limit
    payload_bytes_used = cursor - (payload_start - record_start)
    for col_idx, serial_type in enumerate(serial_types):
        value_length = _get_serial_type_length(serial_type)
        if value_length > 0:
            bytes_remaining = local_payload_length - payload_bytes_used
            local_value_length = min(value_length, bytes_remaining)
            affinity = _get_serial_type_affinity(serial_type)
            is_partial = local_value_length < value_length

            if local_value_length > 0:
                title = f"Column {col_idx} ({affinity})"
                if is_partial:
                    title += " (partial)"
                ranges.append({
                    "start": record_start + cursor,
                    "end": record_start + cursor + local_value_length - 1,
                    "targets": ["hex"],
                    "title": title,
                    "type": section_type,
                    "convert": _get_serial_type_convert(serial_type) if not is_partial else None,
                })
                cursor += local_value_length
                payload_bytes_used += local_value_length

            if payload_bytes_used >= local_payload_length:
                break

    # Apply colors
    for idx, item in enumerate(ranges):
        classes = [palette[idx % len(palette)]]
        if item.get("is_pointer"):
            classes.append("pointer-text")
        item["classes"] = classes
    label_ranges.extend(ranges)

    # Overflow page pointer
    if has_overflow:
        label_ranges.append({
            "start": record_start + cursor,
            "end": record_start + cursor + 3,
            "targets": ["hex"],
            "title": "Overflow page number",
            "type": section_type,
            "convert": "be_u32",
            "classes": ["overflow", "pointer-text"],
        })
        cursor += 4

    # Border around entire cell
    label_ranges.append({
        "start": record_start,
        "end": record_start + cursor - 1,
        "classes": ["header-border"],
        "targets": ["hex"],
        "title": section_type + (" (overflow)" if has_overflow else ""),
        "type": section_type,
        "border": True,
    })


def _parse_table_index(label_ranges: list, data: memoryview, record_start: int, usable_size: int):
    """Parse an index leaf cell (page type 10)."""
    _parse_index_cell(label_ranges, data, record_start, usable_size,
                      page_type=10, has_child_pointer=False)


def _parse_interior_index(label_ranges: list, data: memoryview, record_start: int, usable_size: int):
    """Parse an index interior cell (page type 2)."""
    _parse_index_cell(label_ranges, data, record_start, usable_size,
                      page_type=2, has_child_pointer=True)


def _get_serial_type_length(serial_type: int) -> int:
    """Return the byte length for a given serial type."""
    if serial_type == 0:
        return 0  # NULL
    elif serial_type == 1:
        return 1  # 8-bit signed int
    elif serial_type == 2:
        return 2  # 16-bit BE signed int
    elif serial_type == 3:
        return 3  # 24-bit BE signed int
    elif serial_type == 4:
        return 4  # 32-bit BE signed int
    elif serial_type == 5:
        return 6  # 48-bit BE signed int
    elif serial_type == 6:
        return 8  # 64-bit BE signed int
    elif serial_type == 7:
        return 8  # IEEE 754 float
    elif serial_type == 8:
        return 0  # Integer 0
    elif serial_type == 9:
        return 0  # Integer 1
    elif serial_type >= 12 and serial_type % 2 == 0:
        return (serial_type - 12) // 2  # BLOB
    elif serial_type >= 13 and serial_type % 2 == 1:
        return (serial_type - 13) // 2  # TEXT
    return 0


def _get_serial_type_affinity(serial_type: int) -> str:
    """Return the SQLite storage class name for a given serial type."""
    if serial_type == 0:
        return "NULL"
    elif serial_type in (1, 2, 3, 4, 5, 6, 8, 9):
        return "INTEGER"
    elif serial_type == 7:
        return "REAL"
    elif serial_type >= 12 and serial_type % 2 == 0:
        return "BLOB"
    elif serial_type >= 13 and serial_type % 2 == 1:
        return "TEXT"
    return "UNKNOWN"


def _get_serial_type_convert(serial_type: int) -> str:
    """Return the convert type string for a given serial type."""
    if serial_type == 0:
        return "null"
    elif serial_type in (1, 2, 3, 4, 5, 6):
        return "be_int"
    elif serial_type == 7:
        return "be_float"
    elif serial_type in (8, 9):
        return "const_int"
    elif serial_type >= 12 and serial_type % 2 == 0:
        return '[BLOB]'
    elif serial_type >= 13 and serial_type % 2 == 1:
        return "utf8"
    return None