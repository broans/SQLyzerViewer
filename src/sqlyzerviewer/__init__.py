def create_app(default_db_path=None):
    from flask import Flask
    from flask_compress import Compress

    app = Flask(__name__, template_folder="templates", static_folder="static")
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
    Compress(app)

    from .routes import bp as routes_bp

    app.register_blueprint(routes_bp)
    return app
