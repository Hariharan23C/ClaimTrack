"""Dashboard intelligence routes and database-driven analytics."""

from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, jsonify, render_template
from flask_login import login_required
from sqlalchemy import func

from app.extensions import db
from app.models import ActivityLog, Claim, Product, Repair, Warranty

dashboard_bp = Blueprint("dashboard", __name__)


def _month_start(year: int, month: int) -> date:
    return date(year, month, 1)


def _subtract_months(ref_date: date, months: int) -> date:
    total_months = ref_date.year * 12 + (ref_date.month - 1) - months
    year = total_months // 12
    month = (total_months % 12) + 1
    return date(year, month, 1)


def build_dashboard_metrics() -> dict:
    """Compute real-time KPI counts and Chart.js datasets from the database."""
    today = date.today()

    total_products = Product.query.count()
    warranties = Warranty.query.all()
    active_warranties = sum(1 for w in warranties if w.status == "Active")
    expired_warranties = sum(1 for w in warranties if w.status == "Expired")
    upcoming_warranties = sum(1 for w in warranties if w.status == "Upcoming")

    expiring_soon = [
        w
        for w in warranties
        if w.status == "Active" and 0 <= (w.expiry_date - today).days <= 30
    ]
    expiring_soon.sort(key=lambda w: w.expiry_date)

    total_claims = Claim.query.count()
    status_rows = (
        db.session.query(Claim.status, func.count(Claim.id))
        .group_by(Claim.status)
        .all()
    )
    status_map = {status: count for status, count in status_rows}

    pending_only = status_map.get(Claim.STATUS_PENDING, 0)
    under_review_only = status_map.get(Claim.STATUS_UNDER_REVIEW, 0)
    pending_claims = pending_only + under_review_only
    approved_claims = status_map.get(Claim.STATUS_APPROVED, 0)
    rejected_claims = status_map.get(Claim.STATUS_REJECTED, 0)
    resolved_claims = status_map.get(Claim.STATUS_RESOLVED, 0)
    duplicate_claims = Claim.query.filter_by(is_potential_duplicate=True).count()

    total_repairs = Repair.query.count()
    repair_cost_sum = db.session.query(func.coalesce(func.sum(Repair.cost), 0)).scalar()
    total_repair_cost = Decimal(str(repair_cost_sum or 0))

    # Build 6-month trend from real submission_date and repair_date values
    month_starts = [_subtract_months(today, offset) for offset in range(5, -1, -1)]
    month_labels = [m.strftime("%b %Y") for m in month_starts]
    month_keys = [(m.year, m.month) for m in month_starts]

    earliest_date = month_starts[0]
    recent_claim_dates = (
        db.session.query(Claim.submission_date)
        .filter(Claim.submission_date >= earliest_date)
        .all()
    )
    recent_repair_dates = (
        db.session.query(Repair.repair_date)
        .filter(Repair.repair_date >= earliest_date)
        .all()
    )

    claims_by_month = {k: 0 for k in month_keys}
    for (d,) in recent_claim_dates:
        key = (d.year, d.month)
        if key in claims_by_month:
            claims_by_month[key] += 1

    repairs_by_month = {k: 0 for k in month_keys}
    for (d,) in recent_repair_dates:
        key = (d.year, d.month)
        if key in repairs_by_month:
            repairs_by_month[key] += 1

    # Product distribution by category
    category_rows = (
        db.session.query(Product.category, func.count(Product.id))
        .group_by(Product.category)
        .order_by(func.count(Product.id).desc())
        .all()
    )

    chart_data = {
        "claims_status": {
            "labels": ["Pending", "Under Review", "Approved", "Rejected", "Resolved"],
            "values": [
                pending_only,
                under_review_only,
                approved_claims,
                rejected_claims,
                resolved_claims,
            ],
        },
        "warranty_status": {
            "labels": ["Active", "Expired", "Upcoming"],
            "values": [active_warranties, expired_warranties, upcoming_warranties],
        },
        "monthly_trend": {
            "labels": month_labels,
            "claims": [claims_by_month[k] for k in month_keys],
            "repairs": [repairs_by_month[k] for k in month_keys],
        },
        "categories": {
            "labels": [row[0] for row in category_rows],
            "values": [row[1] for row in category_rows],
        },
    }

    recent_claims = (
        Claim.query.order_by(Claim.submission_date.desc(), Claim.id.desc())
        .limit(6)
        .all()
    )
    recent_activities = (
        ActivityLog.query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(8)
        .all()
    )

    return {
        "total_products": total_products,
        "total_warranties": len(warranties),
        "active_warranties": active_warranties,
        "expired_warranties": expired_warranties,
        "upcoming_warranties": upcoming_warranties,
        "expiring_soon": expiring_soon[:5],
        "total_claims": total_claims,
        "pending_claims": pending_claims,
        "pending_only": pending_only,
        "under_review_only": under_review_only,
        "approved_claims": approved_claims,
        "rejected_claims": rejected_claims,
        "resolved_claims": resolved_claims,
        "duplicate_claims": duplicate_claims,
        "total_repairs": total_repairs,
        "total_repair_cost": total_repair_cost,
        "recent_claims": recent_claims,
        "recent_activities": recent_activities,
        "chart_data": chart_data,
    }


@dashboard_bp.route("/dashboard")
@login_required
def index():
    """Render the main SaaS analytics dashboard."""
    metrics = build_dashboard_metrics()
    return render_template("dashboard/index.html", **metrics)


@dashboard_bp.route("/dashboard/api/analytics")
@login_required
def analytics_data():
    """JSON endpoint returning live database-driven Chart.js datasets."""
    metrics = build_dashboard_metrics()
    return jsonify(metrics["chart_data"])
