"""Authorization decorators for role-based access control."""

from functools import wraps

from flask import abort, flash, redirect, url_for
from flask_login import current_user, login_required


def admin_required(view_func):
    """Restrict access to authenticated users with the Admin role."""

    @wraps(view_func)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            flash("Administrator privileges are required for this action.", "danger")
            return redirect(url_for("dashboard.index"))
        return view_func(*args, **kwargs)

    return wrapped


def claim_reviewer_required(view_func):
    """Restrict claim status management to Admins or authorized Service Agents."""

    @wraps(view_func)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.can_manage_claim_status:
            abort(403)
        return view_func(*args, **kwargs)

    return wrapped
