"""Authentication forms for ClaimTrack."""

from flask_wtf import FlaskForm
from wtforms import BooleanField, EmailField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError

from app.models import User


class LoginForm(FlaskForm):
    """User login form."""

    email = EmailField(
        "Email Address",
        validators=[DataRequired(), Email(), Length(max=150)],
        render_kw={"placeholder": "name@company.com", "autocomplete": "email"},
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(min=1, max=128)],
        render_kw={"placeholder": "Enter your password", "autocomplete": "current-password"},
    )
    remember_me = BooleanField("Keep me signed in")
    submit = SubmitField("Sign In")


class RegisterForm(FlaskForm):
    """User registration form."""

    full_name = StringField(
        "Full Name",
        validators=[DataRequired(), Length(min=2, max=120)],
        render_kw={"placeholder": "Alex Morgan", "autocomplete": "name"},
    )
    email = EmailField(
        "Work Email",
        validators=[DataRequired(), Email(), Length(max=150)],
        render_kw={"placeholder": "alex@servicecenter.com", "autocomplete": "email"},
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(min=8, max=128)],
        render_kw={"placeholder": "Minimum 8 characters", "autocomplete": "new-password"},
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(),
            EqualTo("password", message="Passwords must match."),
        ],
        render_kw={"placeholder": "Repeat password", "autocomplete": "new-password"},
    )
    submit = SubmitField("Create Account")

    def validate_email(self, field):
        """Ensure email addresses are unique case-insensitively."""
        normalized = field.data.strip().lower()
        if User.query.filter_by(email=normalized).first():
            raise ValidationError("An account with this email address already exists.")
