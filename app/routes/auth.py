"""Authentication routes for login, registration, logout, and profile."""

from urllib.parse import urlsplit

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db
from app.forms.auth_forms import ChangePasswordForm, LoginForm, RegisterForm
from app.models import User
from app.services.claim_service import log_activity

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user and start a session."""
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()

        if user is None or not user.check_password(form.password.data):
            flash("Invalid email address or password.", "danger")
            return render_template("auth/login.html", form=form), 401

        if not user.is_active:
            flash("Your account has been deactivated. Contact an administrator.", "warning")
            return render_template("auth/login.html", form=form), 403

        login_user(user, remember=form.remember_me.data)
        flash(f"Welcome back, {user.full_name}.", "success")

        next_page = request.args.get("next", "")
        if next_page and urlsplit(next_page).netloc == "" and next_page.startswith("/"):
            return redirect(next_page)
        return redirect(url_for("dashboard.index"))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new user account.

    The very first user registered in an empty database is assigned the Admin role;
    subsequent self-registrations receive the Service Agent role.
    """
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    is_first_user = User.query.count() == 0
    form = RegisterForm()

    if form.validate_on_submit():
        role = User.ROLE_ADMIN if is_first_user else User.ROLE_AGENT
        user = User(
            full_name=form.full_name.data.strip(),
            email=form.email.data.strip().lower(),
            role=role,
            can_approve_claims=is_first_user,
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.flush()

        log_activity(
            user_id=user.id,
            action="Account Registered",
            entity_type="user",
            entity_id=user.id,
            details=f"{user.full_name} registered as {user.role_label}.",
        )
        db.session.commit()

        flash(
            f"Account created as {user.role_label}. Please sign in to continue.",
            "success",
        )
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form, is_first_user=is_first_user)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """End the current user session via CSRF-protected POST."""
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    """View the authenticated user's profile and handle password updates."""
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            flash("Current password is incorrect.", "danger")
            return render_template("auth/profile.html", form=form), 400

        current_user.set_password(form.new_password.data)
        log_activity(
            user_id=current_user.id,
            action="Password Changed",
            entity_type="user",
            entity_id=current_user.id,
            details=f"{current_user.full_name} updated account password.",
        )
        db.session.commit()
        flash("Your password has been updated.", "success")
        return redirect(url_for("auth.profile"))

    return render_template("auth/profile.html", form=form)
