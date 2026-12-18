"""Application factory and core wiring for ClaimTrack."""

import os
import sys
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, url_for
from sqlalchemy import inspect
from werkzeug.middleware.proxy_fix import ProxyFix

from app.cli import register_cli_commands
from app.extensions import csrf, db, login_manager, migrate
from config import CONFIG_BY_NAME


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure a Flask application instance."""
    resolved_config = config_name or os.environ.get("FLASK_ENV", "development")
    config_class = CONFIG_BY_NAME.get(resolved_config, CONFIG_BY_NAME["development"])

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Ensure instance (SQLite DB) and upload directories exist
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)

    # Initialize core extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to access ClaimTrack."
    login_manager.login_message_category = "info"
    csrf.init_app(app)

    @login_manager.unauthorized_handler
    def handle_unauthorized():
        if request.path.startswith("/api/"):
            return jsonify({"error": "Authentication required."}), 401
        return redirect(url_for("auth.login", next=request.url))

    # Import models so SQLAlchemy metadata is registered
    from app import models  # noqa: F401

    # Register Blueprints
    from app.routes.api import api_bp
    from app.routes.auth import auth_bp
    from app.routes.claims import claims_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.main import main_bp
    from app.routes.products import products_bp
    from app.routes.repairs import repairs_bp
    from app.routes.users import users_bp
    from app.routes.warranties import warranties_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(products_bp)
    app.register_blueprint(warranties_bp)
    app.register_blueprint(claims_bp)
    app.register_blueprint(repairs_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(api_bp)

    # Register CLI commands and error handlers
    register_cli_commands(app)
    _register_error_handlers(app)

    # Ensure database tables exist when launched via `flask run` or WSGI,
    # while leaving `flask db` migration commands untouched.
    is_migrate_cmd = any(arg in ("db", "migrate", "upgrade", "downgrade") for arg in sys.argv)
    if not app.config.get("TESTING") and not is_migrate_cmd:
        with app.app_context():
            if not inspect(db.engine).has_table("users"):
                db.create_all()

    return app


def _register_error_handlers(app: Flask) -> None:
    """Attach clean HTML/JSON error pages for common HTTP errors."""

    @app.errorhandler(403)
    def forbidden_error(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Permission denied."}), 403
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found_error(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Resource not found."}), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def payload_too_large(_error):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Uploaded file exceeds 10 MB limit."}), 413
        return render_template("errors/413.html"), 413

    @app.errorhandler(500)
    def internal_error(_error):
        db.session.rollback()
        if request.path.startswith("/api/"):
            return jsonify({"error": "Internal server error."}), 500
        return render_template("errors/500.html"), 500
