"""Warranty management routes with automatic active/expired status calculation."""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.forms.core_forms import WarrantyForm
from app.models import Product, Warranty
from app.services.claim_service import log_activity
from app.utils.decorators import admin_required

warranties_bp = Blueprint("warranties", __name__, url_prefix="/warranties")


def _populate_product_choices(form: WarrantyForm) -> None:
    products = Product.query.order_by(Product.name.asc()).all()
    form.product_id.choices = [(p.id, f"{p.name} ({p.serial_number})") for p in products]


@warranties_bp.route("/")
@login_required
def list_warranties():
    """List warranties with search and status filtering."""
    search = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "").strip()

    query = Warranty.query.join(Product)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Warranty.provider.ilike(pattern),
                Warranty.coverage_type.ilike(pattern),
                Product.name.ilike(pattern),
                Product.serial_number.ilike(pattern),
            )
        )

    warranties = query.order_by(Warranty.expiry_date.desc(), Warranty.id.desc()).all()
    if status_filter:
        warranties = [w for w in warranties if w.status.lower() == status_filter.lower()]

    return render_template(
        "warranties/list.html",
        warranties=warranties,
        search=search,
        selected_status=status_filter,
    )


@warranties_bp.route("/new", methods=["GET", "POST"])
@login_required
def create_warranty():
    """Link a new warranty to a registered product."""
    products = Product.query.order_by(Product.name.asc()).all()
    if not products:
        flash("Register a product before adding warranty coverage.", "warning")
        return redirect(url_for("products.create_product"))

    form = WarrantyForm()
    _populate_product_choices(form)

    if request.method == "GET":
        preselected_product = request.args.get("product_id", type=int)
        if preselected_product and any(p.id == preselected_product for p in products):
            form.product_id.data = preselected_product

    if form.validate_on_submit():
        product = db.session.get(Product, form.product_id.data)
        if not product:
            flash("Selected product was not found.", "danger")
            return render_template("warranties/form.html", form=form, is_edit=False)

        warranty = Warranty(
            product_id=product.id,
            provider=form.provider.data.strip(),
            coverage_type=form.coverage_type.data,
            coverage_details=form.coverage_details.data.strip(),
            start_date=form.start_date.data,
            expiry_date=form.expiry_date.data,
        )
        db.session.add(warranty)
        db.session.flush()

        log_activity(
            user_id=current_user.id,
            action="Warranty Linked",
            entity_type="warranty",
            entity_id=warranty.id,
            details=f"Added {warranty.coverage_type} warranty ({warranty.status}) for {product.serial_number}.",
        )
        db.session.commit()

        flash(f"Warranty linked to '{product.name}' ({warranty.status}).", "success")
        return redirect(url_for("warranties.view_warranty", warranty_id=warranty.id))

    return render_template("warranties/form.html", form=form, is_edit=False)


@warranties_bp.route("/<int:warranty_id>")
@login_required
def view_warranty(warranty_id: int):
    """Display warranty details and linked claims."""
    warranty = db.get_or_404(Warranty, warranty_id)
    return render_template("warranties/detail.html", warranty=warranty)


@warranties_bp.route("/<int:warranty_id>/edit", methods=["GET", "POST"])
@login_required
def edit_warranty(warranty_id: int):
    """Edit an existing warranty record."""
    warranty = db.get_or_404(Warranty, warranty_id)
    form = WarrantyForm(obj=warranty)
    _populate_product_choices(form)

    if form.validate_on_submit():
        product = db.session.get(Product, form.product_id.data)
        if not product:
            flash("Selected product was not found.", "danger")
            return render_template(
                "warranties/form.html", form=form, is_edit=True, warranty=warranty
            )

        warranty.product_id = product.id
        warranty.provider = form.provider.data.strip()
        warranty.coverage_type = form.coverage_type.data
        warranty.coverage_details = form.coverage_details.data.strip()
        warranty.start_date = form.start_date.data
        warranty.expiry_date = form.expiry_date.data

        log_activity(
            user_id=current_user.id,
            action="Warranty Updated",
            entity_type="warranty",
            entity_id=warranty.id,
            details=f"Updated warranty for {product.serial_number} (Status: {warranty.status}).",
        )
        db.session.commit()

        flash("Warranty record updated.", "success")
        return redirect(url_for("warranties.view_warranty", warranty_id=warranty.id))

    return render_template("warranties/form.html", form=form, is_edit=True, warranty=warranty)


@warranties_bp.route("/<int:warranty_id>/delete", methods=["POST"])
@admin_required
def delete_warranty(warranty_id: int):
    """Delete a warranty record (Admin only)."""
    warranty = db.get_or_404(Warranty, warranty_id)
    product_name = warranty.product.name
    db.session.delete(warranty)
    log_activity(
        user_id=current_user.id,
        action="Warranty Deleted",
        entity_type="warranty",
        entity_id=None,
        details=f"Deleted warranty on product {product_name}.",
    )
    db.session.commit()

    flash("Warranty record deleted.", "info")
    return redirect(url_for("warranties.list_warranties"))
