"""REST JSON APIs, live duplicate-check, CSV exports, and secure attachment downloads."""

import csv
import io
from datetime import date
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    jsonify,
    request,
    send_from_directory,
)
from flask_login import login_required
from sqlalchemy import or_

from app.extensions import db
from app.models import Claim, Product, Repair, Warranty
from app.routes.dashboard import build_dashboard_metrics
from app.services.claim_service import detect_duplicate_claim

api_bp = Blueprint("api", __name__)


def _sanitize_csv_cell(value) -> str:
    """Neutralize spreadsheet formula injection characters in CSV exports."""
    text = "" if value is None else str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@api_bp.route("/api/products")
@login_required
def list_products_api():
    """Return JSON list of registered products."""
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    query = Product.query
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Product.name.ilike(pattern),
                Product.serial_number.ilike(pattern),
                Product.brand.ilike(pattern),
            )
        )
    if category:
        query = query.filter(Product.category == category)

    products = query.order_by(Product.id.desc()).all()
    return jsonify({"count": len(products), "products": [p.to_dict() for p in products]})


@api_bp.route("/api/products/<int:product_id>/dependencies")
@login_required
def product_dependencies_api(product_id: int):
    """Return warranties and claims linked to a specific product for dynamic forms."""
    product = db.get_or_404(Product, product_id)
    return jsonify(
        {
            "product_id": product.id,
            "product_name": product.name,
            "serial_number": product.serial_number,
            "warranty_status": product.warranty_status,
            "warranties": [w.to_dict() for w in product.warranties],
            "claims": [c.to_dict() for c in product.claims],
        }
    )


@api_bp.route("/api/warranties")
@login_required
def list_warranties_api():
    """Return JSON list of warranties with live calculated status."""
    warranties = Warranty.query.order_by(Warranty.expiry_date.desc()).all()
    return jsonify(
        {"count": len(warranties), "warranties": [w.to_dict() for w in warranties]}
    )


@api_bp.route("/api/claims")
@login_required
def list_claims_api():
    """Return JSON list of claims."""
    claims = Claim.query.order_by(Claim.submission_date.desc(), Claim.id.desc()).all()
    return jsonify({"count": len(claims), "claims": [c.to_dict() for c in claims]})


@api_bp.route("/api/claims/check-duplicate", methods=["POST"])
@login_required
def check_duplicate_api():
    """Run live duplicate-claim screening for form preview."""
    payload = request.get_json(silent=True) or {}
    product_id = payload.get("product_id")
    issue_title = (payload.get("issue_title") or "").strip()
    description = (payload.get("description") or "").strip()
    raw_date = payload.get("submission_date")

    if not product_id or not str(product_id).isdigit():
        return jsonify({"is_duplicate": False, "reason": None})

    try:
        sub_date = date.fromisoformat(raw_date) if raw_date else date.today()
    except ValueError:
        sub_date = date.today()

    is_dup, reason, match_id = detect_duplicate_claim(
        product_id=int(product_id),
        issue_title=issue_title,
        description=description,
        submission_date=sub_date,
    )
    match_claim = db.session.get(Claim, match_id) if match_id else None
    return jsonify(
        {
            "is_duplicate": is_dup,
            "reason": reason,
            "matching_claim_id": match_id,
            "matching_claim_number": match_claim.claim_number if match_claim else None,
        }
    )


@api_bp.route("/api/repairs")
@login_required
def list_repairs_api():
    """Return JSON list of repair history records."""
    repairs = Repair.query.order_by(Repair.repair_date.desc(), Repair.id.desc()).all()
    return jsonify({"count": len(repairs), "repairs": [r.to_dict() for r in repairs]})


@api_bp.route("/api/dashboard/summary")
@login_required
def dashboard_summary_api():
    """Return full dashboard KPIs and Chart.js datasets as JSON."""
    metrics = build_dashboard_metrics()
    return jsonify(
        {
            "kpis": {
                "total_products": metrics["total_products"],
                "total_warranties": metrics["total_warranties"],
                "active_warranties": metrics["active_warranties"],
                "expired_warranties": metrics["expired_warranties"],
                "upcoming_warranties": metrics["upcoming_warranties"],
                "total_claims": metrics["total_claims"],
                "pending_claims": metrics["pending_claims"],
                "approved_claims": metrics["approved_claims"],
                "rejected_claims": metrics["rejected_claims"],
                "resolved_claims": metrics["resolved_claims"],
                "duplicate_claims": metrics["duplicate_claims"],
                "total_repairs": metrics["total_repairs"],
                "total_repair_cost": float(metrics["total_repair_cost"]),
            },
            "charts": metrics["chart_data"],
        }
    )


@api_bp.route("/export/<string:resource>.csv")
@login_required
def export_csv(resource: str):
    """Export products, claims, or repairs as a sanitized CSV download."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    if resource == "products":
        writer.writerow(
            ["ID", "Name", "Serial Number", "Brand", "Category", "Purchase Date", "Customer", "Warranty Status"]
        )
        for p in Product.query.order_by(Product.id.asc()).all():
            writer.writerow(
                [
                    p.id,
                    _sanitize_csv_cell(p.name),
                    _sanitize_csv_cell(p.serial_number),
                    _sanitize_csv_cell(p.brand),
                    _sanitize_csv_cell(p.category),
                    p.purchase_date.isoformat(),
                    _sanitize_csv_cell(p.customer_name or ""),
                    _sanitize_csv_cell(p.warranty_status),
                ]
            )
    elif resource == "claims":
        writer.writerow(
            ["Claim #", "Product", "Serial #", "Issue Title", "Submission Date", "Status", "Potential Duplicate", "Duplicate Reason"]
        )
        for c in Claim.query.order_by(Claim.id.asc()).all():
            writer.writerow(
                [
                    _sanitize_csv_cell(c.claim_number),
                    _sanitize_csv_cell(c.product.name),
                    _sanitize_csv_cell(c.product.serial_number),
                    _sanitize_csv_cell(c.issue_title),
                    c.submission_date.isoformat(),
                    _sanitize_csv_cell(c.status),
                    "Yes" if c.is_potential_duplicate else "No",
                    _sanitize_csv_cell(c.duplicate_reason or ""),
                ]
            )
    elif resource == "repairs":
        writer.writerow(
            ["ID", "Repair Date", "Product", "Serial #", "Claim #", "Service Agent", "Issue", "Action Taken", "Status", "Cost"]
        )
        for r in Repair.query.order_by(Repair.id.asc()).all():
            writer.writerow(
                [
                    r.id,
                    r.repair_date.isoformat(),
                    _sanitize_csv_cell(r.product.name),
                    _sanitize_csv_cell(r.product.serial_number),
                    _sanitize_csv_cell(r.claim.claim_number if r.claim else ""),
                    _sanitize_csv_cell(r.service_agent_name),
                    _sanitize_csv_cell(r.issue),
                    _sanitize_csv_cell(r.action_taken),
                    _sanitize_csv_cell(r.status),
                    f"{r.cost:.2f}",
                ]
            )
    else:
        abort(404)

    return Response(
        buffer.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f"attachment; filename=claimtrack_{resource}.csv"
        },
    )


@api_bp.route("/files/<string:entity>/<int:record_id>")
@login_required
def download_attachment(entity: str, record_id: int):
    """Serve uploaded receipts, claim attachments, and repair invoices to signed-in users."""
    stored_path = None
    download_name = None

    if entity == "product":
        record = db.get_or_404(Product, record_id)
        stored_path = record.receipt_filename
        download_name = record.receipt_original_name
    elif entity == "claim":
        record = db.get_or_404(Claim, record_id)
        stored_path = record.attachment_filename
        download_name = record.attachment_original_name
    elif entity == "repair":
        record = db.get_or_404(Repair, record_id)
        stored_path = record.invoice_filename
        download_name = record.invoice_original_name
    else:
        abort(404)

    if not stored_path:
        abort(404)

    upload_root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    full_path = (upload_root / stored_path).resolve()
    if not str(full_path).startswith(str(upload_root)) or not full_path.is_file():
        abort(404)

    return send_from_directory(
        directory=str(upload_root),
        path=stored_path,
        download_name=download_name or full_path.name,
        as_attachment=False,
    )
