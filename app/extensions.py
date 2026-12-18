"""Shared Flask extensions initialized without binding to a specific app.

Keeping extensions here prevents circular imports when models and routes
need access to `db` or `login_manager`.
"""

from flask_login import LoginManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()
