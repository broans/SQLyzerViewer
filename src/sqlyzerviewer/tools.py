import struct
import ctypes
from typing import Tuple

def parse_be16(data: memoryview):
    return struct.unpack(">H", data[:2])[0]

def parse_be32(data: memoryview):
    return struct.unpack(">I", data[:4])[0]

def parse_be_i32(data: memoryview):
    """Parse big-endian signed 32-bit integer."""
    return struct.unpack(">i", data[:4])[0]

def parse_u8(data: memoryview):
    """Parse unsigned 8-bit integer."""
    return data[0]

def parse_utf8(data: memoryview):
    """Parse UTF-8 string, stripping null terminator if present."""
    raw = bytes(data).rstrip(b'\x00')
    return raw.decode('utf-8', errors='replace')


def parse_varint(data: memoryview):
    """Parse a SQLite varint from data."""
    hex_str = ''
    for i in range(min(9, len(data))):
        byte = data[i]
        hex_str += f'{byte:02x}'
        if byte & 0x80 == 0:
            break
    value, _ = convert_varint(hex_str)
    return value


def parse_be_int(data: memoryview):
    """Parse a big-endian signed integer of variable length (1-8 bytes)."""
    return decode_twos_complement(bytes(data))


def parse_be_float(data: memoryview):
    """Parse a big-endian IEEE 754 64-bit float."""
    return struct.unpack(">d", bytes(data[:8]))[0]


def convert_blob(data: memoryview):
    """Convert blob data to hex representation."""
    return bytes(data).hex()


# Conversion registry: maps convert type to function
CONVERTERS = {
    "u8": parse_u8,
    "be_u16": parse_be16,
    "be_u32": parse_be32,
    "be_i32": parse_be_i32,
    "utf8": parse_utf8,
    "varint": parse_varint,
    "be_int": parse_be_int,
    "be_float": parse_be_float,
    "blob": convert_blob,
    "null": lambda data: None,
    "const_int": lambda data: None,  # Value is implicit from serial type (8=0, 9=1)
}


def convert_value(convert_type: str, data: memoryview):
    """Convert bytes to a value based on the conversion type.

    Returns the converted value, or None if conversion fails or type is unknown.
    """
    if not convert_type or convert_type not in CONVERTERS:
        return None
    try:
        return CONVERTERS[convert_type](data)
    except (struct.error, IndexError, UnicodeDecodeError):
        return None

def convert_varint(hx: str) -> Tuple[int, int] | None:
    nibble = 0
    uX = 0

    for i in range(0, 16, 2):
        x = (int(hx[i], 16) << 4) + int(hx[i + 1], 16)
        uX = (uX << 7) + (x & 0x7f)
        nibble += 2
        if x & 0x80 == 0:
            break

    if nibble == 16 and nibble < len(hx):
        x = (int(hx[nibble], 16) << 4) + int(hx[nibble + 1], 16)
        uX = (uX << 8) + x
        nibble += 2
    return ctypes.c_longlong(uX).value, nibble // 2

def varint_to_int(offset: int, data_view: memoryview) -> Tuple[int, int]:
    """
    :param offset: Offset within the memoryview where the varint begins
    :param data_view: Memory view
    :return value: Varint value
    :return length: Varint length
    """
    hex_str = ''
    for i in range(offset, min(offset + 9, len(data_view))):
        byte = data_view[i]
        hex_str += f'{byte:02x}'
        if byte & 0x80 == 0:
            break
    if not hex_str:
        return 0, 1
    last_byte = int(hex_str[-2:], 16)
    if last_byte & 0x80:
        hex_str = hex_str[:-2] + format(last_byte & 0x7f, '02x')
    return convert_varint(hex_str)

def decode_twos_complement(encoded: bytes):
    """Computation of the two's complement of an integer represented with a series of bytes"""
    bit_length = len(encoded) * 8
    if 0 != bit_length % 8 or len(encoded) == 0:
        raise ValueError("Encoded bytes length must be a positive multiple of 8 bits")
    encoded_int = int.from_bytes(encoded, byteorder="big")
    mask = 2 ** (bit_length - 1)
    value = -(encoded_int & mask) + (encoded_int & ~mask)
    return value


def parse_integer(serial_type: int, cursor: int, payload: memoryview) -> Tuple[int, int]:
    """Will parse an integer given a specific serial type and start"""
    if not (1 <= serial_type <= 9):
        raise ValueError("Serial type must be between 1 and 9")

    cell_lengths = {1: 1, 2: 2, 3: 3, 4: 4, 5: 6, 6: 8, 7: 8, 8: 0, 9: 0}
    if serial_type == 8:
        return 0, cell_lengths[serial_type]
    elif serial_type == 9:
        return 1, cell_lengths[serial_type]

    data = payload[cursor : cursor + cell_lengths[serial_type]].tobytes()
    if serial_type == 7:
        return struct.unpack(">d", data)[0], cell_lengths[serial_type]
    return decode_twos_complement(data), cell_lengths[serial_type]


def parse_text(serial_type: int, cursor: int, payload: memoryview, encoding: str):
    """Will parse a text given a specific serial type, encoding and start"""

    if serial_type < 13 or serial_type % 2 != 1:
        raise ValueError("Serial type must be odd and >= 13 to parse text")

    # N≥13 and odd / (N-13)/2 / String (text encoding) & (N-13)/2 bytes in length. Nul terminator is not stored.
    cell_length = int((serial_type - 13) / 2)
    raw_string = payload[cursor : cursor + cell_length].tobytes()
    # Can raise UnicodeDecodeError
    decoded = raw_string.decode(encoding)

    if len(raw_string) != cell_length:
        err = f"Text content size mismatch. Size: {len(raw_string)}, expected: {cell_length}"
        raise ValueError(err)
    return decoded, cell_length


def parse_blob(serial_type: int, cursor: int, payload: memoryview):
    """Parse cell blob content"""
    # N≥12 and even / (N-12)/2 / BLOB that is (N-12)/2 bytes in length.
    cell_length = int((serial_type - 12) / 2)
    blob_cell = payload[cursor : cursor + cell_length]

    if cell_length != len(blob_cell):
        err = f"Blob content size mismatch. Size: {len(blob_cell)}, expected: {cell_length}"
        raise ValueError(err)
    return bytes(blob_cell), cell_length
