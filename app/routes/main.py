"""Main entry routes and health-check endpoint for ClaimTrack."""

from flask import Blueprint, current_app, jsonify, redirect, render_template, url_for
from flask_login import current_user

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def index():
    """Redirect authenticated users to the dashboard, otherwise show welcome page."""
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    db_uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    db_engine = "PostgreSQL" if db_uri.startswith("postgresql") else "SQLite"
    return render_template("index.html", db_engine=db_engine)


@main_bp.route("/health")
def health_check():
    """Simple JSON endpoint to verify the server is alive."""
    return jsonify({"status": "ok", "app": "ClaimTrack"})
