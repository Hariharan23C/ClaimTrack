"""Entry point for running the ClaimTrack development server."""

from sqlalchemy import inspect

from app import create_app
from app.extensions import db

app = create_app()

if __name__ == "__main__":
    with app.app_context():
        if not inspect(db.engine).has_table("users"):
            db.create_all()
    app.run(debug=True)
