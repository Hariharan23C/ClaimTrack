"""Application factory and core wiring for ClaimTrack."""

import os
from pathlib import Path

from flask import Flask, render_template

from config import CONFIG_BY_NAME
from app.extensions import csrf, db, migrate


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure a Flask application instance."""
    resolved_config = config_name or os.environ.get("FLASK_ENV", "development")
    config_class = CONFIG_BY_NAME.get(resolved_config, CONFIG_BY_NAME["development"])

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    # Ensure instance (SQLite DB) and upload directories exist
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    # Initialize core extensions
    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    # Register Blueprints
    from app.routes.main import main_bp

    app.register_blueprint(main_bp)

    # Register application-wide error handlers
    _register_error_handlers(app)

    return app


def _register_error_handlers(app: Flask) -> None:
    """Attach clean HTML error pages for common HTTP errors."""

    @app.errorhandler(404)
    def not_found_error(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        return render_template("errors/500.html"), 500
