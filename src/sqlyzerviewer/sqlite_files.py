from pathlib import Path


def resolve_db_path(db_name, default_db_path):
    default_path = Path(default_db_path).resolve()
    if default_path.name != db_name:
        raise FileNotFoundError("Database file not found")
    if not default_path.is_file():
        raise FileNotFoundError("Database file not found")
    return default_path


def get_related_files(db_path):
    wal_path = Path(f"{db_path}-wal")
    journal_path = Path(f"{db_path}-journal")
    files = {"db": db_path}
    if wal_path.exists():
        files["wal"] = wal_path
    if journal_path.exists():
        files["journal"] = journal_path
    return files
