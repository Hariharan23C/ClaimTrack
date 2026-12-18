"""Product management CRUD routes with search and filtering."""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.forms.core_forms import ProductForm
from app.models import Product
from app.services.claim_service import log_activity
from app.services.file_service import delete_uploaded_file, save_uploaded_file
from app.utils.decorators import admin_required

products_bp = Blueprint("products", __name__, url_prefix="/products")


@products_bp.route("/")
@login_required
def list_products():
    """List registered products with search and category/warranty filters."""
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    warranty_filter = request.args.get("warranty", "").strip()

    query = Product.query

    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Product.name.ilike(pattern),
                Product.serial_number.ilike(pattern),
                Product.brand.ilike(pattern),
                Product.customer_name.ilike(pattern),
            )
        )

    if category:
        query = query.filter(Product.category == category)

    products = query.order_by(Product.created_at.desc(), Product.id.desc()).all()

    if warranty_filter:
        products = [p for p in products if p.warranty_status.lower() == warranty_filter.lower()]

    return render_template(
        "products/list.html",
        products=products,
        categories=Product.CATEGORIES,
        search=search,
        selected_category=category,
        selected_warranty=warranty_filter,
    )


@products_bp.route("/new", methods=["GET", "POST"])
@login_required
def create_product():
    """Register a new product."""
    form = ProductForm()
    if form.validate_on_submit():
        receipt_path, receipt_orig = save_uploaded_file(form.receipt_file.data, "products")
        product = Product(
            name=form.name.data.strip(),
            serial_number=form.serial_number.data.strip().upper(),
            brand=form.brand.data.strip(),
            category=form.category.data,
            purchase_date=form.purchase_date.data,
            customer_name=(form.customer_name.data or "").strip() or None,
            notes=(form.notes.data or "").strip() or None,
            receipt_filename=receipt_path,
            receipt_original_name=receipt_orig,
            created_by_id=current_user.id,
        )
        db.session.add(product)
        db.session.flush()

        log_activity(
            user_id=current_user.id,
            action="Product Registered",
            entity_type="product",
            entity_id=product.id,
            details=f"Registered {product.name} ({product.serial_number}).",
        )
        db.session.commit()

        flash(f"Product '{product.name}' registered successfully.", "success")
        return redirect(url_for("products.view_product", product_id=product.id))

    return render_template("products/form.html", form=form, is_edit=False)


@products_bp.route("/<int:product_id>")
@login_required
def view_product(product_id: int):
    """Display product details, warranties, claims, and repair history."""
    product = db.get_or_404(Product, product_id)
    return render_template("products/detail.html", product=product)


@products_bp.route("/<int:product_id>/edit", methods=["GET", "POST"])
@login_required
def edit_product(product_id: int):
    """Edit an existing product record."""
    product = db.get_or_404(Product, product_id)
    form = ProductForm(product_id=product.id, obj=product)

    if form.validate_on_submit():
        product.name = form.name.data.strip()
        product.serial_number = form.serial_number.data.strip().upper()
        product.brand = form.brand.data.strip()
        product.category = form.category.data
        product.purchase_date = form.purchase_date.data
        product.customer_name = (form.customer_name.data or "").strip() or None
        product.notes = (form.notes.data or "").strip() or None

        if form.receipt_file.data and form.receipt_file.data.filename:
            old_receipt = product.receipt_filename
            receipt_path, receipt_orig = save_uploaded_file(form.receipt_file.data, "products")
            product.receipt_filename = receipt_path
            product.receipt_original_name = receipt_orig
            delete_uploaded_file(old_receipt)

        log_activity(
            user_id=current_user.id,
            action="Product Updated",
            entity_type="product",
            entity_id=product.id,
            details=f"Updated product {product.name} ({product.serial_number}).",
        )
        db.session.commit()

        flash(f"Product '{product.name}' updated.", "success")
        return redirect(url_for("products.view_product", product_id=product.id))

    return render_template("products/form.html", form=form, is_edit=True, product=product)


@products_bp.route("/<int:product_id>/delete", methods=["POST"])
@admin_required
def delete_product(product_id: int):
    """Delete a product and its cascading records (Admin only)."""
    product = db.get_or_404(Product, product_id)
    label = f"{product.name} ({product.serial_number})"
    files_to_remove = [product.receipt_filename]
    files_to_remove.extend(c.attachment_filename for c in product.claims)
    files_to_remove.extend(r.invoice_filename for r in product.repairs)
    db.session.delete(product)
    log_activity(
        user_id=current_user.id,
        action="Product Deleted",
        entity_type="product",
        entity_id=None,
        details=f"Deleted product {label}.",
    )
    db.session.commit()
    for path in files_to_remove:
        delete_uploaded_file(path)

    flash(f"Product '{label}' deleted.", "info")
    return redirect(url_for("products.list_products"))
