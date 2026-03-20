"""WSGI entry point for production deployment.

Usage with gunicorn:
    gunicorn --bind 127.0.0.1:5000 wsgi:application

The database path must be set via the DEFAULT_DB_PATH environment variable:
    DEFAULT_DB_PATH=/path/to/database.db gunicorn wsgi:application
"""
import os
from pathlib import Path

from sqlyzerviewer import create_app

db_path_str = os.environ.get("DEFAULT_DB_PATH")
if not db_path_str:
    raise RuntimeError("DEFAULT_DB_PATH environment variable must be set")

db_path = Path(db_path_str).resolve()
if not db_path.is_file():
    raise RuntimeError(f"Database file not found: {db_path}")

application = create_app(default_db_path=db_path)
