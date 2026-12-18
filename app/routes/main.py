"""Main entry routes and health-check endpoint for ClaimTrack."""

from flask import Blueprint, current_app, jsonify, render_template

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    """Render the initial ClaimTrack landing page."""
    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    db_engine = "PostgreSQL" if db_uri.startswith("postgresql") else "SQLite"
    return render_template("index.html", db_engine=db_engine)


@main_bp.route("/health")
def health_check():
    """Simple JSON endpoint to verify the server is alive."""
    return jsonify({"status": "ok", "app": "ClaimTrack"})
