import struct

# Valid WAL magic numbers (big-endian and little-endian native checksums)
_VALID_MAGIC = {0x377F0682, 0x377F0683}

# Valid SQLite page sizes: powers of 2 from 512 to 65536
_VALID_PAGE_SIZES = {1 << n for n in range(9, 17)}


def read_header(wal_path):
    file_size = wal_path.stat().st_size
    if file_size < 32:
        raise ValueError("WAL file too small for header (need 32 bytes, "
                         f"got {file_size})")

    with wal_path.open("rb") as handle:
        header = handle.read(32)

    magic, version, page_size_raw, checkpoint_seq = struct.unpack(">IIII", header[:16])
    page_size = 65536 if page_size_raw == 1 else page_size_raw

    if magic not in _VALID_MAGIC:
        raise ValueError(f"Invalid WAL magic number: 0x{magic:08X}")

    if version != 3007000:
        raise ValueError(f"Unsupported WAL version: {version}")

    if page_size not in _VALID_PAGE_SIZES:
        raise ValueError(f"Invalid WAL page size: {page_size}")

    return {
        "magic": magic,
        "version": version,
        "page_size": page_size,
        "checkpoint_seq": checkpoint_seq,
    }


def get_frame_count(wal_path, page_size):
    if page_size not in _VALID_PAGE_SIZES:
        raise ValueError(f"Invalid WAL page size: {page_size}")
    file_size = wal_path.stat().st_size
    frame_size = 24 + page_size
    if file_size < 32:
        return 0
    payload_size = file_size - 32
    remainder = payload_size % frame_size
    if remainder != 0:
        raise ValueError(
            "WAL file contains a partial frame "
            f"(payload_size={payload_size}, frame_size={frame_size}, remainder={remainder})"
        )
    return payload_size // frame_size


def read_wal_header_data(wal_path):
    """Read the raw 32-byte WAL header as data (for unit 0)."""
    header = read_header(wal_path)  # validates first
    with wal_path.open("rb") as handle:
        data = handle.read(32)
    meta = {
        "page_size": header["page_size"],
        "frame_count": get_frame_count(wal_path, header["page_size"]),
    }
    return data, meta


def read_frame(wal_path, frame_index):
    """Read a WAL frame, returning frame header + page payload combined."""
    header = read_header(wal_path)
    page_size = header["page_size"]
    frame_count = get_frame_count(wal_path, page_size)

    if frame_index < 1 or frame_index > frame_count:
        raise ValueError("Frame index out of range")

    frame_size = 24 + page_size
    offset = 32 + (frame_index - 1) * frame_size

    with wal_path.open("rb") as handle:
        handle.seek(offset)
        frame_data = handle.read(frame_size)

    if len(frame_data) < frame_size:
        raise ValueError("Unable to read full frame")

    page_number, commit, salt1, salt2, checksum1, checksum2 = struct.unpack(
        ">IIIIII", frame_data[:24])

    meta = {
        "page_size": page_size,
        "frame_count": frame_count,
        "magic": header["magic"],
        "version": header["version"],
        "checkpoint_seq": header["checkpoint_seq"],
        "page_number": page_number,
        "commit": commit,
        "salt1": salt1,
        "salt2": salt2,
        "checksum1": checksum1,
        "checksum2": checksum2,
    }
    return frame_data, meta
