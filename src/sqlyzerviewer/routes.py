from collections import OrderedDict
from pathlib import Path
from typing import Any

from flask import Blueprint, current_app, jsonify, render_template, request

from . import config
from .hexrender import format_rows
from .parsers import db as db_parser
from .parsers import wal as wal_parser
from .signatures import DatabaseInfo, get_label_ranges
from .sqlite_files import get_related_files, resolve_db_path

bp = Blueprint("hexviewer", __name__)

MAX_PAYLOAD_CACHE_ITEMS = 256
MAX_DB_INFO_CACHE_ITEMS = 64
DEFAULT_UNITS_LIMIT = 200
MAX_UNITS_LIMIT = 1000
PARSER_ERRORS = (ValueError, IndexError, OSError)

_CACHE: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
_DB_INFO_CACHE: OrderedDict[tuple[str, tuple[int, int]], DatabaseInfo] = OrderedDict()


def _json_error(message, status=400):
    response = jsonify({"error": message})
    response.status_code = status
    return response


def _lru_get(cache: OrderedDict, key):
    value = cache.get(key)
    if value is not None:
        cache.move_to_end(key)
    return value


def _lru_set(cache: OrderedDict, key, value, max_items: int):
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > max_items:
        cache.popitem(last=False)


def _file_fingerprint(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def _resolve_requested_db(db_name: str) -> Path:
    default_db_path = current_app.config.get("DEFAULT_DB_PATH")
    if not default_db_path:
        raise ValueError("No database configured")
    return resolve_db_path(db_name, default_db_path)


def _get_db_info(db_path: Path) -> DatabaseInfo:
    """Get or create DatabaseInfo for a database file."""
    cache_key = (str(db_path), _file_fingerprint(db_path))
    cached = _lru_get(_DB_INFO_CACHE, cache_key)
    if cached is not None:
        return cached

    with db_path.open("rb") as handle:
        header_data = memoryview(handle.read(100))
    if len(header_data) < 100:
        raise ValueError("Database header is too small")

    db_info = DatabaseInfo.from_header(header_data)
    _lru_set(_DB_INFO_CACHE, cache_key, db_info, MAX_DB_INFO_CACHE_ITEMS)
    return db_info


def _cache_key(db_path: Path, file_path: Path, file_key: str, unit: int):
    return (
        str(db_path),
        _file_fingerprint(db_path),
        file_key,
        str(file_path),
        _file_fingerprint(file_path),
        unit,
    )


def _get_encoding(db_path):
    _, encoding = db_parser.read_header(db_path)
    return encoding


def _parse_non_negative_int_arg(name: str, default: int):
    raw = request.args.get(name)
    if raw is None:
        return default, None
    try:
        value = int(raw)
    except ValueError:
        return None, _json_error(f"{name} must be an integer")
    if value < 0:
        return None, _json_error(f"{name} must be >= 0")
    return value, None


def _parse_units_pagination():
    offset, error = _parse_non_negative_int_arg("offset", 0)
    if error:
        return None, None, error
    limit, error = _parse_non_negative_int_arg("limit", DEFAULT_UNITS_LIMIT)
    if error:
        return None, None, error
    if limit == 0:
        return None, None, _json_error("limit must be > 0")
    return offset, min(limit, MAX_UNITS_LIMIT), None


def _build_unit_window(first_unit: int, total_units: int, offset: int, limit: int):
    if total_units <= 0:
        return [], 0

    max_offset = max(total_units - limit, 0)
    effective_offset = min(offset, max_offset)
    end_index = min(effective_offset + limit, total_units)
    units = [first_unit + index for index in range(effective_offset, end_index)]
    return units, effective_offset


def _unit_window_meta(
    *,
    total_units: int,
    first_unit: int,
    offset: int,
    limit: int,
    units: list[int],
) -> dict[str, Any]:
    window_start = units[0] if units else None
    window_end = units[-1] if units else None
    return {
        "unit_total": total_units,
        "unit_min": first_unit if total_units else None,
        "unit_max": first_unit + total_units - 1 if total_units else None,
        "unit_offset": offset,
        "unit_limit": limit,
        "unit_window_start": window_start,
        "unit_window_end": window_end,
        "has_prev_window": offset > 0,
        "has_next_window": (offset + len(units)) < total_units,
    }


@bp.route("/")
def index():
    default_db_path = current_app.config.get("DEFAULT_DB_PATH")
    if not default_db_path:
        return _json_error("No database configured", status=400)
    selected_db = Path(default_db_path).name
    return render_template(
        "index.html",
        selected_db=selected_db,
        column_style=_column_style(),
    )


@bp.route("/view/<path:db_name>")
def view(db_name):
    try:
        db_path = _resolve_requested_db(db_name)
    except ValueError as exc:
        return _json_error(str(exc), status=400)
    except FileNotFoundError as exc:
        return _json_error(str(exc), status=404)

    return render_template(
        "index.html",
        selected_db=db_path.name,
        column_style=_column_style(),
    )


@bp.route("/api/<path:db_name>/files")
def api_files(db_name):
    try:
        db_path = _resolve_requested_db(db_name)
    except ValueError as exc:
        return _json_error(str(exc), status=400)
    except FileNotFoundError as exc:
        return _json_error(str(exc), status=404)

    related = get_related_files(db_path)
    files = []
    for key, path in related.items():
        files.append({"key": key, "path": Path(path).name})
    return jsonify({"files": files})


@bp.route("/api/<path:db_name>/units")
def api_units(db_name):
    file_key = request.args.get("file")
    if not file_key:
        return _json_error("Missing file parameter")

    offset, limit, error = _parse_units_pagination()
    if error:
        return error

    try:
        db_path = _resolve_requested_db(db_name)
    except ValueError as exc:
        return _json_error(str(exc), status=400)
    except FileNotFoundError as exc:
        return _json_error(str(exc), status=404)

    related = get_related_files(db_path)
    if file_key not in related:
        return _json_error("File not available", status=404)

    if file_key == "db":
        try:
            page_size, encoding = db_parser.read_header(db_path)
            page_count = db_parser.get_page_count(db_path, page_size)
        except PARSER_ERRORS as exc:
            return _json_error(str(exc), status=400)
        units, effective_offset = _build_unit_window(1, page_count, offset, limit)
        meta = {
            "page_size": page_size,
            "page_count": page_count,
            "encoding": encoding,
            **_unit_window_meta(
                total_units=page_count,
                first_unit=1,
                offset=effective_offset,
                limit=limit,
                units=units,
            ),
        }
        return jsonify({"units": units, "meta": meta})

    if file_key == "wal":
        wal_path = related["wal"]
        try:
            header = wal_parser.read_header(wal_path)
            frame_count = wal_parser.get_frame_count(wal_path, header["page_size"])
            encoding = _get_encoding(db_path)
        except PARSER_ERRORS as exc:
            return _json_error(str(exc), status=400)
        total_units = frame_count + 1  # include WAL header as unit 0
        units, effective_offset = _build_unit_window(0, total_units, offset, limit)
        meta = {
            "page_size": header["page_size"],
            "frame_count": frame_count,
            "encoding": encoding,
            **_unit_window_meta(
                total_units=total_units,
                first_unit=0,
                offset=effective_offset,
                limit=limit,
                units=units,
            ),
        }
        return jsonify({"units": units, "meta": meta})

    return _json_error("Unsupported file type", status=400)


@bp.route("/api/<path:db_name>/read")
def api_read(db_name):
    file_key = request.args.get("file")
    unit_raw = request.args.get("unit")
    if not file_key or not unit_raw:
        return _json_error("Missing parameters")

    try:
        unit = int(unit_raw)
    except ValueError:
        return _json_error("Unit must be an integer")

    try:
        db_path = _resolve_requested_db(db_name)
    except ValueError as exc:
        return _json_error(str(exc), status=400)
    except FileNotFoundError as exc:
        return _json_error(str(exc), status=404)

    related = get_related_files(db_path)
    if file_key not in related:
        return _json_error("File not available", status=404)

    try:
        file_path = Path(related[file_key])
        cache_key = _cache_key(db_path, file_path, file_key, unit)
    except PARSER_ERRORS as exc:
        return _json_error(str(exc), status=400)

    cached = _lru_get(_CACHE, cache_key)
    if cached is not None:
        return jsonify(cached)

    db_info = None

    if file_key == "db":
        try:
            data, meta = db_parser.read_page(db_path, unit)
            start_offset = (unit - 1) * meta["page_size"]
            db_info = _get_db_info(db_path)
        except PARSER_ERRORS as exc:
            return _json_error(str(exc), status=400)

    elif file_key == "wal":
        wal_path = Path(related["wal"])
        try:
            if unit == 0:
                data, meta = wal_parser.read_wal_header_data(wal_path)
                start_offset = 0
            else:
                data, meta = wal_parser.read_frame(wal_path, unit)
                frame_size = 24 + meta["page_size"]
                start_offset = 32 + (unit - 1) * frame_size
            meta["encoding"] = _get_encoding(db_path)
            db_info = _get_db_info(db_path)
        except PARSER_ERRORS as exc:
            return _json_error(str(exc), status=400)

    else:
        return _json_error("Unsupported file type", status=400)

    try:
        label_ranges = get_label_ranges(file_key, unit, data, meta, db_info)
        rows = format_rows(data, start_offset=start_offset, label_ranges=label_ranges)
    except PARSER_ERRORS as exc:
        return _json_error(f"Failed to parse unit {unit}: {exc}", status=400)

    meta["row_width"] = config.WIDTH
    meta["group_size"] = config.GROUP_SIZE
    meta["start_offset"] = start_offset
    payload = {"meta": meta, "rows": rows}
    _lru_set(_CACHE, cache_key, payload, MAX_PAYLOAD_CACHE_ITEMS)
    return jsonify(payload)


def _column_style():
    group_boundaries = (config.WIDTH - 1) // config.GROUP_SIZE if config.GROUP_SIZE > 0 else 0
    hex_chars = (2 * config.WIDTH) + (config.WIDTH - 1) + group_boundaries
    text_chars = config.WIDTH
    return (
        f"--offset-width: {config.OFFSET_WIDTH_CH}ch; "
        f"--hex-width: {hex_chars}ch; "
        f"--text-width: {text_chars}ch; "
        f"--gap-offset-hex: {config.GAP_OFFSET_HEX_CH}ch; "
        f"--gap-hex-text: {config.GAP_HEX_TEXT_CH}ch;"
    )
