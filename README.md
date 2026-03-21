# SQLyzerViewer

A read-only hex viewer for SQLite database files and WAL files. Renders pages and WAL frames with annotated byte-level labels for headers, cell pointer arrays, b-tree records, pointer maps, freeblocks, and more.

## Install

```bash
pip install .
```

For production deployment with gunicorn:

```bash
pip install ".[prod]"
```

## Usage

```bash
sqlyzerviewer path/to/database.db
sqlyzerviewer path/to/database.db --host 0.0.0.0 --port 8080
```

Then open `http://127.0.0.1:5000` in a browser.

## Screenshots

### Light theme

![SQLyzerViewer light theme](docs/images/light_theme.png)

### Dark theme

![SQLyzerViewer dark theme](docs/images/dark_theme.png)

### Production (gunicorn)

```bash
DEFAULT_DB_PATH=/path/to/database.db gunicorn --bind 127.0.0.1:5000 wsgi:application
```

## License

MIT
