from pathlib import Path

from flask import Blueprint, current_app, jsonify, render_template, request

from .parsers import db as db_parser
from .parsers import wal as wal_parser
from .hexrender import format_rows
from .signatures import get_label_ranges, DatabaseInfo
from . import config
from .sqlite_files import get_related_files, resolve_db_path

bp = Blueprint("hexviewer", __name__)

_CACHE = {}
_DB_INFO_CACHE = {}  # Keyed by db_path, stores DatabaseInfo for each database


def _get_db_info(db_path) -> DatabaseInfo:
    """Get or create DatabaseInfo for a database file."""
    cache_key = str(db_path)
    if cache_key not in _DB_INFO_CACHE:
        # Read page 1 to extract database info
        with db_path.open("rb") as handle:
            header_data = memoryview(handle.read(100))
        _DB_INFO_CACHE[cache_key] = DatabaseInfo.from_header(header_data)
    return _DB_INFO_CACHE[cache_key]


def _json_error(message, status=400):
    response = jsonify({"error": message})
    response.status_code = status
    return response


def _cache_key(db_path, file_key, unit):
    return f"{db_path}::{file_key}::{unit}"


def _get_encoding(db_path):
    _, encoding = db_parser.read_header(db_path)
    return encoding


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
    default_db_path = current_app.config.get("DEFAULT_DB_PATH")
    if not default_db_path:
        return _json_error("No database configured", status=400)
    try:
        db_path = resolve_db_path(db_name, default_db_path)
    except (ValueError, FileNotFoundError) as exc:
        return _json_error(str(exc), status=404)

    return render_template(
        "index.html",
        selected_db=db_path.name,
        column_style=_column_style(),
    )


@bp.route("/api/<path:db_name>/files")
def api_files(db_name):
    default_db_path = current_app.config.get("DEFAULT_DB_PATH")
    if not default_db_path:
        return _json_error("No database configured", status=400)
    try:
        db_path = resolve_db_path(db_name, default_db_path)
    except (ValueError, FileNotFoundError) as exc:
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

    default_db_path = current_app.config.get("DEFAULT_DB_PATH")
    if not default_db_path:
        return _json_error("No database configured", status=400)
    try:
        db_path = resolve_db_path(db_name, default_db_path)
    except (ValueError, FileNotFoundError) as exc:
        return _json_error(str(exc), status=404)

    related = get_related_files(db_path)
    if file_key not in related:
        return _json_error("File not available", status=404)

    if file_key == "db":
        page_size, encoding = db_parser.read_header(db_path)
        page_count = db_parser.get_page_count(db_path, page_size)
        units = list(range(1, page_count + 1))
        meta = {"page_size": page_size, "page_count": page_count, "encoding": encoding}
        return jsonify({"units": units, "meta": meta})

    if file_key == "wal":
        wal_path = related["wal"]
        try:
            header = wal_parser.read_header(wal_path)
        except ValueError as exc:
            return _json_error(str(exc), status=400)
        frame_count = wal_parser.get_frame_count(wal_path, header["page_size"])
        units = list(range(0, frame_count + 1))  # 0 = WAL header
        meta = {
            "page_size": header["page_size"],
            "frame_count": frame_count,
            "encoding": _get_encoding(db_path),
        }
        return jsonify({"units": units, "meta": meta})

    if file_key == "journal":
        return _json_error("Journal parsing not implemented", status=501)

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
        default_db_path = current_app.config.get("DEFAULT_DB_PATH")
        if not default_db_path:
            return _json_error("No database configured", status=400)
        db_path = resolve_db_path(db_name, default_db_path)
    except (ValueError, FileNotFoundError) as exc:
        return _json_error(str(exc), status=404)

    related = get_related_files(db_path)
    if file_key not in related:
        return _json_error("File not available", status=404)

    cache_key = _cache_key(db_path, file_key, unit)
    if cache_key in _CACHE:
        return jsonify(_CACHE[cache_key])

    db_info = None

    if file_key == "db":
        try:
            data, meta = db_parser.read_page(db_path, unit)
        except ValueError as exc:
            return _json_error(str(exc), status=400)
        start_offset = (unit - 1) * meta["page_size"]
        db_info = _get_db_info(db_path)

    elif file_key == "wal":
        wal_path = related["wal"]
        try:
            if unit == 0:
                data, meta = wal_parser.read_wal_header_data(wal_path)
                start_offset = 0
            else:
                data, meta = wal_parser.read_frame(wal_path, unit)
                frame_size = 24 + meta["page_size"]
                start_offset = 32 + (unit - 1) * frame_size
        except ValueError as exc:
            return _json_error(str(exc), status=400)
        meta["encoding"] = _get_encoding(db_path)
        db_info = _get_db_info(db_path)

    elif file_key == "journal":
        return _json_error("Journal parsing not implemented", status=501)

    else:
        return _json_error("Unsupported file type", status=400)

    label_ranges = get_label_ranges(file_key, unit, data, meta, db_info)
    meta["row_width"] = config.WIDTH
    meta["group_size"] = config.GROUP_SIZE
    meta["start_offset"] = start_offset
    payload = {
        "meta": meta,
        "rows": format_rows(data, start_offset=start_offset, label_ranges=label_ranges),
    }
    _CACHE[cache_key] = payload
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
