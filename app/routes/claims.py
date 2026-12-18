"""Claim management routes with rule-based duplicate detection and workflow status updates."""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.forms.core_forms import ClaimForm, ClaimStatusForm
from app.models import Claim, Product, Warranty
from app.services.claim_service import (
    detect_duplicate_claim,
    generate_claim_number,
    log_activity,
)
from app.services.file_service import delete_uploaded_file, save_uploaded_file
from app.utils.decorators import admin_required, claim_reviewer_required

claims_bp = Blueprint("claims", __name__, url_prefix="/claims")


def _populate_claim_form_choices(form: ClaimForm) -> None:
    products = Product.query.order_by(Product.name.asc()).all()
    form.product_id.choices = [(p.id, f"{p.name} ({p.serial_number})") for p in products]

    warranties = Warranty.query.join(Product).order_by(Warranty.expiry_date.desc()).all()
    form.warranty_id.choices = [(0, "Auto-detect active warranty (recommended)")] + [
        (w.id, f"{w.product.serial_number} — {w.coverage_type} ({w.status}, exp {w.expiry_date})")
        for w in warranties
    ]


@claims_bp.route("/")
@login_required
def list_claims():
    """List claims with search, status, and duplicate flags."""
    search = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "").strip()
    duplicate_filter = request.args.get("duplicates", "").strip()

    query = Claim.query.join(Product)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Claim.claim_number.ilike(pattern),
                Claim.issue_title.ilike(pattern),
                Product.name.ilike(pattern),
                Product.serial_number.ilike(pattern),
            )
        )

    if status_filter:
        query = query.filter(Claim.status == status_filter)

    if duplicate_filter == "only":
        query = query.filter(Claim.is_potential_duplicate.is_(True))

    claims = query.order_by(Claim.submission_date.desc(), Claim.id.desc()).all()
    return render_template(
        "claims/list.html",
        claims=claims,
        status_choices=Claim.STATUS_CHOICES,
        search=search,
        selected_status=status_filter,
        duplicate_filter=duplicate_filter,
    )


@claims_bp.route("/new", methods=["GET", "POST"])
@login_required
def create_claim():
    """Submit a new warranty claim and run duplicate detection."""
    products = Product.query.order_by(Product.name.asc()).all()
    if not products:
        flash("Register a product before submitting a warranty claim.", "warning")
        return redirect(url_for("products.create_product"))

    form = ClaimForm()
    _populate_claim_form_choices(form)

    if request.method == "GET":
        preselected_product = request.args.get("product_id", type=int)
        if preselected_product and any(p.id == preselected_product for p in products):
            form.product_id.data = preselected_product
        form.warranty_id.data = 0

    if form.validate_on_submit():
        product = db.session.get(Product, form.product_id.data)
        if not product:
            flash("Selected product does not exist.", "danger")
            return render_template("claims/form.html", form=form)

        chosen_warranty_id = form.warranty_id.data or 0
        warranty = None
        if chosen_warranty_id > 0:
            warranty = db.session.get(Warranty, chosen_warranty_id)
            if not warranty or warranty.product_id != product.id:
                flash(
                    "Selected warranty does not belong to the chosen product.",
                    "danger",
                )
                return render_template("claims/form.html", form=form)
        else:
            warranty = product.active_warranty or product.latest_warranty

        is_dup, dup_reason, dup_of_id = detect_duplicate_claim(
            product_id=product.id,
            issue_title=form.issue_title.data.strip(),
            description=form.description.data.strip(),
            submission_date=form.submission_date.data,
        )

        attachment_path, attachment_orig = save_uploaded_file(form.attachment_file.data, "claims")

        claim = Claim(
            claim_number=generate_claim_number(form.submission_date.data),
            product_id=product.id,
            warranty_id=warranty.id if warranty else None,
            submitted_by_id=current_user.id,
            issue_title=form.issue_title.data.strip(),
            description=form.description.data.strip(),
            submission_date=form.submission_date.data,
            status=Claim.STATUS_PENDING,
            attachment_filename=attachment_path,
            attachment_original_name=attachment_orig,
            is_potential_duplicate=is_dup,
            duplicate_reason=dup_reason,
            duplicate_of_id=dup_of_id,
        )
        db.session.add(claim)
        db.session.flush()

        log_activity(
            user_id=current_user.id,
            action="Claim Submitted",
            entity_type="claim",
            entity_id=claim.id,
            details=f"Submitted {claim.claim_number} for {product.serial_number}"
            + (" [Duplicate Flagged]" if is_dup else ""),
        )
        db.session.commit()

        if is_dup:
            flash(
                f"Claim {claim.claim_number} submitted, but flagged as a possible duplicate: {dup_reason}",
                "warning",
            )
        elif not warranty or not warranty.is_active:
            flash(
                f"Claim {claim.claim_number} submitted. Note: this product currently has no active warranty.",
                "warning",
            )
        else:
            flash(f"Claim {claim.claim_number} submitted successfully.", "success")

        return redirect(url_for("claims.view_claim", claim_id=claim.id))

    return render_template("claims/form.html", form=form)


@claims_bp.route("/<int:claim_id>")
@login_required
def view_claim(claim_id: int):
    """Display claim details, duplicate alerts, linked repairs, and status controls."""
    claim = db.get_or_404(Claim, claim_id)
    status_form = ClaimStatusForm(
        status=claim.status,
        resolution_notes=claim.resolution_notes or "",
    )
    return render_template("claims/detail.html", claim=claim, status_form=status_form)


@claims_bp.route("/<int:claim_id>/status", methods=["POST"])
@claim_reviewer_required
def update_claim_status(claim_id: int):
    """Update claim workflow status (Admin or authorized Service Agent)."""
    claim = db.get_or_404(Claim, claim_id)
    form = ClaimStatusForm()

    if form.validate_on_submit():
        previous_status = claim.status
        claim.status = form.status.data
        claim.resolution_notes = (form.resolution_notes.data or "").strip() or None
        claim.reviewed_by_id = current_user.id

        log_activity(
            user_id=current_user.id,
            action="Claim Status Updated",
            entity_type="claim",
            entity_id=claim.id,
            details=f"{claim.claim_number} moved from {previous_status} to {claim.status}.",
        )
        db.session.commit()
        flash(f"Claim {claim.claim_number} updated to '{claim.status}'.", "success")
    else:
        flash("Could not update claim status. Check your input.", "danger")

    return redirect(url_for("claims.view_claim", claim_id=claim.id))


@claims_bp.route("/<int:claim_id>/delete", methods=["POST"])
@admin_required
def delete_claim(claim_id: int):
    """Delete a claim record (Admin only)."""
    claim = db.get_or_404(Claim, claim_id)
    claim_number = claim.claim_number
    files_to_remove = [claim.attachment_filename] + [r.invoice_filename for r in claim.repairs]
    db.session.delete(claim)
    log_activity(
        user_id=current_user.id,
        action="Claim Deleted",
        entity_type="claim",
        entity_id=None,
        details=f"Deleted claim {claim_number}.",
    )
    db.session.commit()
    for path in files_to_remove:
        delete_uploaded_file(path)

    flash(f"Claim {claim_number} deleted.", "info")
    return redirect(url_for("claims.list_claims"))
