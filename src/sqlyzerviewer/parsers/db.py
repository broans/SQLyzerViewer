import struct


ENCODING_MAP = {
    1: "UTF-8",
    2: "UTF-16le",
    3: "UTF-16be",
}
_SQLITE_MAGIC = b"SQLite format 3\x00"
_VALID_PAGE_SIZES = {1 << n for n in range(9, 16)} | {65536}


def read_header(db_path):
    with db_path.open("rb") as handle:
        header = handle.read(100)
    if len(header) < 100:
        raise ValueError("Database header is too small")
    if header[:16] != _SQLITE_MAGIC:
        raise ValueError("Invalid SQLite database header magic")

    page_size = struct.unpack(">H", header[16:18])[0]
    if page_size == 1:
        page_size = 65536
    if page_size not in _VALID_PAGE_SIZES:
        raise ValueError(f"Invalid database page size: {page_size}")

    encoding_code = struct.unpack(">I", header[56:60])[0]
    encoding = ENCODING_MAP.get(encoding_code, "UTF-8")

    return page_size, encoding


def get_page_count(db_path, page_size):
    if page_size <= 0:
        raise ValueError(f"Invalid page size: {page_size}")
    file_size = db_path.stat().st_size
    if file_size % page_size != 0:
        raise ValueError(
            "Database file size is not a multiple of page size "
            f"(size={file_size}, page_size={page_size})"
        )
    return file_size // page_size


def read_page(db_path, page_index):
    page_size, encoding = read_header(db_path)
    page_count = get_page_count(db_path, page_size)

    if page_index < 1 or page_index > page_count:
        raise ValueError("Page index out of range")

    offset = (page_index - 1) * page_size
    with db_path.open("rb") as handle:
        handle.seek(offset)
        data = memoryview(handle.read(page_size))

    if len(data) < page_size:
        raise ValueError("Unable to read full page")

    meta = {
        "page_size": page_size,
        "page_count": page_count,
        "encoding": encoding,
    }
    return data, meta
