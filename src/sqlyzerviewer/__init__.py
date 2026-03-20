from pathlib import Path

from flask import Flask
from flask_compress import Compress

compress = Compress()


def create_app(default_db_path=None):
    project_root = Path(__file__).resolve().parents[2]
    app = Flask(
        __name__,
        template_folder=str(project_root / "templates"),
        static_folder=str(project_root / "static"),
    )
    if default_db_path:
        app.config["DEFAULT_DB_PATH"] = str(default_db_path)

    # Enable gzip compression for responses > 500 bytes
    app.config["COMPRESS_MIMETYPES"] = [
        "text/html",
        "text/css",
        "text/javascript",
        "application/json",
        "application/javascript",
    ]
    app.config["COMPRESS_MIN_SIZE"] = 500
    compress.init_app(app)

    from .routes import bp as routes_bp

    app.register_blueprint(routes_bp)
    return app
