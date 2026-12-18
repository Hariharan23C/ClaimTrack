"""Admin user & role permission management routes."""

from flask import Blueprint, flash, redirect, render_template, url_for
from flask_login import current_user

from app.extensions import db
from app.models import User
from app.services.claim_service import log_activity
from app.utils.decorators import admin_required

users_bp = Blueprint("users", __name__, url_prefix="/users")


@users_bp.route("/")
@admin_required
def list_users():
    """List all users and role permissions (Admin only)."""
    users = User.query.order_by(User.created_at.asc()).all()
    return render_template("users/list.html", users=users)


@users_bp.route("/<int:user_id>/toggle-approval", methods=["POST"])
@admin_required
def toggle_claim_approval(user_id: int):
    """Grant or revoke claim status review authority for a Service Agent."""
    user = db.get_or_404(User, user_id)
    if user.is_admin:
        flash("Administrators always hold claim review privileges.", "info")
        return redirect(url_for("users.list_users"))

    user.can_approve_claims = not user.can_approve_claims
    state_label = "granted" if user.can_approve_claims else "revoked"
    log_activity(
        user_id=current_user.id,
        action="Agent Permissions Updated",
        entity_type="user",
        entity_id=user.id,
        details=f"Claim review privilege {state_label} for {user.full_name}.",
    )
    db.session.commit()
    flash(f"Claim review privilege {state_label} for {user.full_name}.", "success")
    return redirect(url_for("users.list_users"))


@users_bp.route("/<int:user_id>/toggle-role", methods=["POST"])
@admin_required
def toggle_role(user_id: int):
    """Switch a user between Administrator and Service Agent roles."""
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("You cannot change your own role while signed in.", "warning")
        return redirect(url_for("users.list_users"))

    if user.is_admin:
        user.role = User.ROLE_AGENT
    else:
        user.role = User.ROLE_ADMIN
        user.can_approve_claims = True

    log_activity(
        user_id=current_user.id,
        action="User Role Updated",
        entity_type="user",
        entity_id=user.id,
        details=f"Changed {user.full_name} role to {user.role_label}.",
    )
    db.session.commit()
    flash(f"{user.full_name} is now a {user.role_label}.", "success")
    return redirect(url_for("users.list_users"))


@users_bp.route("/<int:user_id>/toggle-active", methods=["POST"])
@admin_required
def toggle_active(user_id: int):
    """Activate or deactivate a user account."""
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("You cannot deactivate your own active session.", "warning")
        return redirect(url_for("users.list_users"))

    user.is_active_account = not user.is_active_account
    state = "activated" if user.is_active_account else "deactivated"
    log_activity(
        user_id=current_user.id,
        action="Account Status Updated",
        entity_type="user",
        entity_id=user.id,
        details=f"{user.full_name} account {state}.",
    )
    db.session.commit()
    flash(f"Account for {user.full_name} has been {state}.", "info")
    return redirect(url_for("users.list_users"))
