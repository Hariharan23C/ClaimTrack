"""Repair history routes linked to products and claims."""

from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.forms.core_forms import RepairForm
from app.models import Claim, Product, Repair
from app.services.claim_service import log_activity
from app.services.file_service import delete_uploaded_file, save_uploaded_file
from app.utils.decorators import admin_required

repairs_bp = Blueprint("repairs", __name__, url_prefix="/repairs")


def _populate_repair_choices(form: RepairForm) -> None:
    products = Product.query.order_by(Product.name.asc()).all()
    form.product_id.choices = [(p.id, f"{p.name} ({p.serial_number})") for p in products]

    claims = Claim.query.join(Product).order_by(Claim.submission_date.desc()).all()
    form.claim_id.choices = [(0, "None (Standalone / Out-of-warranty service)")] + [
        (c.id, f"{c.claim_number} — {c.product.serial_number}: {c.issue_title[:45]}")
        for c in claims
    ]


@repairs_bp.route("/")
@login_required
def list_repairs():
    """List repair history records with search, status filtering, and cost totals."""
    search = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "").strip()

    query = Repair.query.join(Product).outerjoin(Claim)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Repair.issue.ilike(pattern),
                Repair.action_taken.ilike(pattern),
                Repair.service_agent_name.ilike(pattern),
                Product.name.ilike(pattern),
                Product.serial_number.ilike(pattern),
                Claim.claim_number.ilike(pattern),
            )
        )

    if status_filter:
        query = query.filter(Repair.status == status_filter)

    repairs = query.order_by(Repair.repair_date.desc(), Repair.id.desc()).all()
    total_cost = sum((r.cost for r in repairs), Decimal("0.00"))

    return render_template(
        "repairs/list.html",
        repairs=repairs,
        total_cost=total_cost,
        status_choices=Repair.STATUS_CHOICES,
        search=search,
        selected_status=status_filter,
    )


@repairs_bp.route("/new", methods=["GET", "POST"])
@login_required
def create_repair():
    """Create a new repair record linked to a product and optional claim."""
    products = Product.query.order_by(Product.name.asc()).all()
    if not products:
        flash("Register a product before logging a repair.", "warning")
        return redirect(url_for("products.create_product"))

    form = RepairForm()
    _populate_repair_choices(form)

    if request.method == "GET":
        form.service_agent_name.data = current_user.full_name
        preselected_claim = request.args.get("claim_id", type=int)
        preselected_product = request.args.get("product_id", type=int)

        if preselected_claim:
            claim = db.session.get(Claim, preselected_claim)
            if claim:
                form.claim_id.data = claim.id
                form.product_id.data = claim.product_id
                form.issue.data = claim.issue_title
        elif preselected_product and any(p.id == preselected_product for p in products):
            form.product_id.data = preselected_product
            form.claim_id.data = 0
        else:
            form.claim_id.data = 0

    if form.validate_on_submit():
        product = db.session.get(Product, form.product_id.data)
        if not product:
            flash("Selected product does not exist.", "danger")
            return render_template("repairs/form.html", form=form, is_edit=False)

        claim = None
        chosen_claim_id = form.claim_id.data or 0
        if chosen_claim_id > 0:
            claim = db.session.get(Claim, chosen_claim_id)
            if not claim or claim.product_id != product.id:
                flash(
                    "Selected claim does not belong to the chosen product.",
                    "danger",
                )
                return render_template("repairs/form.html", form=form, is_edit=False)

        invoice_path, invoice_orig = save_uploaded_file(form.invoice_file.data, "repairs")

        repair = Repair(
            product_id=product.id,
            claim_id=claim.id if claim else None,
            agent_id=current_user.id,
            service_agent_name=form.service_agent_name.data.strip(),
            repair_date=form.repair_date.data,
            status=form.status.data,
            issue=form.issue.data.strip(),
            action_taken=form.action_taken.data.strip(),
            cost=form.cost.data,
            invoice_filename=invoice_path,
            invoice_original_name=invoice_orig,
        )
        db.session.add(repair)
        db.session.flush()

        log_activity(
            user_id=current_user.id,
            action="Repair Logged",
            entity_type="repair",
            entity_id=repair.id,
            details=f"Logged {repair.status.lower()} repair for {product.serial_number} (${repair.cost:.2f}).",
        )
        db.session.commit()

        flash("Repair record saved.", "success")
        if claim:
            return redirect(url_for("claims.view_claim", claim_id=claim.id))
        return redirect(url_for("repairs.list_repairs"))

    return render_template("repairs/form.html", form=form, is_edit=False)


@repairs_bp.route("/<int:repair_id>/edit", methods=["GET", "POST"])
@login_required
def edit_repair(repair_id: int):
    """Edit an existing repair record."""
    repair = db.get_or_404(Repair, repair_id)
    form = RepairForm(obj=repair)
    _populate_repair_choices(form)

    if request.method == "GET":
        form.claim_id.data = repair.claim_id or 0

    if form.validate_on_submit():
        product = db.session.get(Product, form.product_id.data)
        if not product:
            flash("Selected product does not exist.", "danger")
            return render_template("repairs/form.html", form=form, is_edit=True, repair=repair)

        claim = None
        chosen_claim_id = form.claim_id.data or 0
        if chosen_claim_id > 0:
            claim = db.session.get(Claim, chosen_claim_id)
            if not claim or claim.product_id != product.id:
                flash(
                    "Selected claim does not belong to the chosen product.",
                    "danger",
                )
                return render_template("repairs/form.html", form=form, is_edit=True, repair=repair)

        repair.product_id = product.id
        repair.claim_id = claim.id if claim else None
        repair.service_agent_name = form.service_agent_name.data.strip()
        repair.repair_date = form.repair_date.data
        repair.status = form.status.data
        repair.issue = form.issue.data.strip()
        repair.action_taken = form.action_taken.data.strip()
        repair.cost = form.cost.data

        if form.invoice_file.data and form.invoice_file.data.filename:
            old_invoice = repair.invoice_filename
            invoice_path, invoice_orig = save_uploaded_file(form.invoice_file.data, "repairs")
            repair.invoice_filename = invoice_path
            repair.invoice_original_name = invoice_orig
            delete_uploaded_file(old_invoice)

        log_activity(
            user_id=current_user.id,
            action="Repair Updated",
            entity_type="repair",
            entity_id=repair.id,
            details=f"Updated repair #{repair.id} for {product.serial_number}.",
        )
        db.session.commit()

        flash("Repair record updated.", "success")
        return redirect(url_for("repairs.list_repairs"))

    return render_template("repairs/form.html", form=form, is_edit=True, repair=repair)


@repairs_bp.route("/<int:repair_id>/delete", methods=["POST"])
@admin_required
def delete_repair(repair_id: int):
    """Delete a repair record (Admin only)."""
    repair = db.get_or_404(Repair, repair_id)
    product_serial = repair.product.serial_number
    old_invoice = repair.invoice_filename
    db.session.delete(repair)
    log_activity(
        user_id=current_user.id,
        action="Repair Deleted",
        entity_type="repair",
        entity_id=None,
        details=f"Deleted repair record on {product_serial}.",
    )
    db.session.commit()
    delete_uploaded_file(old_invoice)

    flash("Repair record deleted.", "info")
    return redirect(url_for("repairs.list_repairs"))
