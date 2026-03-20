import string

from sqlyzerviewer import config

# HTML escape map for text cells - pre-escaped on server to avoid client-side regex
_HTML_ESCAPE = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
}


def _format_text_cells(row_bytes, width):
    """Format text cells with HTML entities pre-escaped."""
    cells = []
    for idx in range(width):
        if idx < len(row_bytes):
            byte_val = row_bytes[idx]
            char = chr(byte_val)
            if char in string.printable and byte_val >= 32:
                # Escape HTML special chars
                cells.append(_HTML_ESCAPE.get(char, char))
            else:
                cells.append(".")
        else:
            cells.append(" ")
    return cells


def _build_label_index(label_ranges):
    """Pre-process label ranges for fast lookup."""
    primary_ranges = []
    border_ranges = []
    for lr in label_ranges or []:
        if lr.get("border"):
            border_ranges.append(lr)
        else:
            primary_ranges.append(lr)
    # Sort by start offset for faster searching
    primary_ranges.sort(key=lambda r: r["start"])
    border_ranges.sort(key=lambda r: r["start"])
    return primary_ranges, border_ranges


def _find_range(ranges, byte_offset):
    """Binary search to find a range containing byte_offset."""
    left, right = 0, len(ranges) - 1
    while left <= right:
        mid = (left + right) // 2
        r = ranges[mid]
        if r["start"] <= byte_offset <= r["end"]:
            return r
        elif byte_offset < r["start"]:
            right = mid - 1
        else:
            left = mid + 1
    # Fallback: linear scan for overlapping ranges
    for r in ranges:
        if r["start"] <= byte_offset <= r["end"]:
            return r
        if r["start"] > byte_offset:
            break
    return None


def _labels_for_row(label_ranges, row_start, row_len, width, label_index=None):
    labels = []
    if label_index is None:
        primary_ranges, border_ranges = _build_label_index(label_ranges)
    else:
        primary_ranges, border_ranges = label_index

    empty_label = {"class": "", "title": ""}
    default_label = {
        "classes": [], "targets": [], "title": "", "type": "",
        "start": None, "end": None, "convert": None, "value": None,
        "border": False, "border_start": None, "border_end": None,
        "border_classes": [], "is_border_first": False, "is_border_last": False
    }

    for idx in range(width):
        if idx >= row_len:
            labels.append(empty_label)
            continue

        byte_offset = row_start + idx

        # Find primary label using binary search
        primary = _find_range(primary_ranges, byte_offset)
        if primary:
            label = {
                "classes": primary.get("classes", []),
                "targets": primary.get("targets", ["hex", "text"]),
                "title": primary.get("title", ""),
                "type": primary.get("type", ""),
                "start": primary["start"],
                "end": primary["end"],
                "convert": primary.get("convert"),
                "value": primary.get("value"),
                "border": False,
                "border_start": None,
                "border_end": None,
                "border_classes": [],
                "is_border_first": False,
                "is_border_last": False,
            }
        else:
            label = default_label.copy()

        # Find border range
        border = _find_range(border_ranges, byte_offset)
        if border:
            label = label.copy() if label is default_label else label
            label["border"] = True
            label["border_start"] = border["start"]
            label["border_end"] = border["end"]
            label["border_classes"] = border.get("classes", [])
            label["is_border_first"] = (byte_offset == border["start"])
            label["is_border_last"] = (byte_offset == border["end"])

        labels.append(label)
    return labels


def _collapse_identical_rows(rows):
    """Collapse consecutive identical rows into a single '*' marker (hexdump-style).

    Rows are considered identical if their hex_cells match.
    A sequence of 2+ identical rows is replaced entirely with a single '*' marker.
    """
    if len(rows) < 2:
        return rows

    collapsed = []
    i = 0

    while i < len(rows):
        current_row = rows[i]

        # Look ahead for identical rows
        j = i + 1
        while j < len(rows) and rows[j]["hex_cells"] == current_row["hex_cells"]:
            j += 1

        identical_count = j - i
        if identical_count >= 2:
            # Replace all identical rows with a single collapse marker
            first_row = rows[i]
            last_row = rows[j - 1]
            collapsed.append({
                "collapsed": True,
                "collapsed_count": identical_count,
                "start_offset_hex": first_row["file_offset_hex"],
                "start_offset_dec": first_row["file_offset_dec"],
                "end_offset_hex": last_row["file_offset_hex"],
                "end_offset_dec": last_row["file_offset_dec"],
                "hex_cells": current_row["hex_cells"],
            })
        else:
            # Single unique row, keep as-is
            collapsed.append(current_row)

        i = j

    return collapsed


def format_rows(data, start_offset=0, label_ranges=None, width=None, collapse=True):
    row_width = width or config.WIDTH
    rows = []
    # Build label index once for all rows
    label_index = _build_label_index(label_ranges) if label_ranges else ([], [])

    for row_index in range(0, len(data), row_width):
        row_bytes = data[row_index: row_index + row_width]
        file_offset = start_offset + row_index
        local_offset = row_index
        rows.append(
            {
                "file_offset_hex": f"{file_offset:08x}",
                "file_offset_dec": str(file_offset),
                "local_offset_hex": f"{local_offset:08x}",
                "local_offset_dec": str(local_offset),
                "hex_cells": [
                    f"{row_bytes[idx]:02x}" if idx < len(row_bytes) else "  "
                    for idx in range(row_width)
                ],
                "text_cells": _format_text_cells(row_bytes, row_width),
                "labels": _labels_for_row(label_ranges, local_offset, len(row_bytes), row_width, label_index),
            }
        )

    if collapse:
        rows = _collapse_identical_rows(rows)

    return rows
