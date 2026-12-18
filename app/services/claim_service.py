"""Business logic for claim generation, duplicate detection, and audit logging."""

import re
import secrets
from datetime import date, timedelta

from app.extensions import db
from app.models import ActivityLog, Claim

_STOPWORDS = {
    "the",
    "a",
    "an",
    "is",
    "are",
    "was",
    "were",
    "and",
    "or",
    "but",
    "for",
    "with",
    "on",
    "in",
    "at",
    "to",
    "of",
    "not",
    "my",
    "it",
    "this",
    "that",
    "device",
    "product",
    "unit",
    "issue",
    "problem",
}


def generate_claim_number(submission_date: date | None = None) -> str:
    """Generate a unique human-readable claim reference number."""
    ref_date = submission_date or date.today()
    date_part = ref_date.strftime("%Y%m%d")
    for _ in range(10):
        suffix = secrets.token_hex(2).upper()
        candidate = f"CLM-{date_part}-{suffix}"
        if not Claim.query.filter_by(claim_number=candidate).first():
            return candidate
    return f"CLM-{date_part}-{secrets.token_hex(4).upper()}"


def _tokenize(text: str) -> set[str]:
    """Normalize text into meaningful lowercase tokens."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) > 2 and w not in _STOPWORDS}


def detect_duplicate_claim(
    product_id: int,
    issue_title: str,
    description: str,
    submission_date: date,
    exclude_claim_id: int | None = None,
) -> tuple[bool, str | None, int | None]:
    """Evaluate rule-based duplicate claim risk against existing product claims.

    Rules evaluated in priority order:
    1. Open active claim ('Pending' or 'Under Review') on the same product within 30 days.
    2. Same-day non-rejected claim on the same product.
    3. High keyword similarity (>= 50% Jaccard overlap or identical issue title) within 90 days.

    Returns (is_duplicate, reason, matching_claim_id).
    """
    existing_claims = (
        Claim.query.filter(Claim.product_id == product_id)
        .order_by(Claim.submission_date.desc(), Claim.id.desc())
        .all()
    )

    if exclude_claim_id is not None:
        existing_claims = [c for c in existing_claims if c.id != exclude_claim_id]

    if not existing_claims:
        return False, None, None

    new_tokens = _tokenize(f"{issue_title} {description}")
    normalized_title = issue_title.strip().lower()

    for existing in existing_claims:
        days_apart = abs((submission_date - existing.submission_date).days)

        # Rule 1: Open claim already active for the same product within 30 days
        if existing.status in (Claim.STATUS_PENDING, Claim.STATUS_UNDER_REVIEW) and days_apart <= 30:
            reason = (
                f"Active {existing.status.lower()} claim {existing.claim_number} already exists "
                f"for this product (submitted {existing.submission_date.isoformat()})."
            )
            return True, reason, existing.id

        # Rule 2: Same-day non-rejected claim for the same product
        if existing.submission_date == submission_date and existing.status != Claim.STATUS_REJECTED:
            reason = (
                f"Another claim ({existing.claim_number}) was already submitted for this product "
                f"on {submission_date.isoformat()}."
            )
            return True, reason, existing.id

        # Rule 3: Similar issue title or overlapping description within 90 days
        if days_apart <= 90 and existing.status != Claim.STATUS_REJECTED:
            existing_title = existing.issue_title.strip().lower()
            if normalized_title and normalized_title == existing_title:
                reason = (
                    f"Identical issue title matches recent claim {existing.claim_number} "
                    f"({existing.status})."
                )
                return True, reason, existing.id

            existing_tokens = _tokenize(f"{existing.issue_title} {existing.description}")
            if new_tokens and existing_tokens:
                union = new_tokens | existing_tokens
                overlap = new_tokens & existing_tokens
                similarity = len(overlap) / len(union)
                if similarity >= 0.50:
                    pct = int(round(similarity * 100))
                    reason = (
                        f"High issue similarity ({pct}% keyword match) with claim "
                        f"{existing.claim_number} submitted on {existing.submission_date.isoformat()}."
                    )
                    return True, reason, existing.id

    return False, None, None


def log_activity(
    user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: int | None,
    details: str,
) -> None:
    """Append an activity log entry to the current database session."""
    entry = ActivityLog(
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details[:255],
    )
    db.session.add(entry)
