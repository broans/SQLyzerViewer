import argparse
from pathlib import Path

from sqlyzerviewer import create_app


def _parse_args():
    parser = argparse.ArgumentParser(description="SQLyzerViewer")
    parser.add_argument("db", help="Path to the SQLite database file")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--debug", action="store_true")
    return parser.parse_args()


def run():
    args = _parse_args()
    db_path = Path(args.db).resolve()
    if not db_path.is_file():
        raise SystemExit(f"Database file not found: {db_path}")

    app = create_app(default_db_path=db_path)
    app.run(host=args.host, port=args.port, debug=args.debug)
