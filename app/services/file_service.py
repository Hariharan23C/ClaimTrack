"""Secure file upload and cleanup utilities for receipts, claim evidence, and invoices."""

from pathlib import Path
from uuid import uuid4

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename


def is_allowed_file(filename: str) -> bool:
    """Return True if the file extension is permitted by app configuration."""
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in current_app.config.get("ALLOWED_EXTENSIONS", set())


def save_uploaded_file(
    file_storage: FileStorage | None, subfolder: str
) -> tuple[str | None, str | None]:
    """Persist an uploaded file safely inside UPLOAD_FOLDER/<subfolder>.

    Returns (relative_storage_path, original_filename) or (None, None) if empty.
    """
    if not file_storage or not file_storage.filename:
        return None, None

    original_name = secure_filename(file_storage.filename)
    if not original_name or not is_allowed_file(original_name):
        raise ValueError("Unsupported file type. Upload PDF, PNG, or JPG files only.")

    upload_root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    target_dir = (upload_root / subfolder).resolve()
    if not str(target_dir).startswith(str(upload_root)):
        raise ValueError("Invalid upload subfolder.")
    target_dir.mkdir(parents=True, exist_ok=True)

    stored_name = f"{uuid4().hex}_{original_name}"
    target_path = target_dir / stored_name
    file_storage.save(target_path)

    relative_path = f"{subfolder}/{stored_name}"
    return relative_path, original_name


def delete_uploaded_file(relative_path: str | None) -> None:
    """Delete a stored upload if it exists safely within UPLOAD_FOLDER."""
    if not relative_path:
        return

    upload_root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    candidate = (upload_root / relative_path).resolve()
    if str(candidate).startswith(str(upload_root)) and candidate.is_file():
        candidate.unlink(missing_ok=True)
