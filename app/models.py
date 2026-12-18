"""Database models for ClaimTrack."""

from datetime import date, datetime, timezone
from decimal import Decimal

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    """Application user supporting Admin and Service Agent roles."""

    __tablename__ = "users"

    ROLE_ADMIN = "admin"
    ROLE_AGENT = "agent"
    VALID_ROLES = (ROLE_ADMIN, ROLE_AGENT)

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=ROLE_AGENT, index=True)
    can_approve_claims = db.Column(db.Boolean, nullable=False, default=False)
    is_active_account = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    products_created = db.relationship(
        "Product",
        back_populates="created_by",
        foreign_keys="Product.created_by_id",
        lazy="dynamic",
    )
    submitted_claims = db.relationship(
        "Claim",
        back_populates="submitted_by",
        foreign_keys="Claim.submitted_by_id",
        lazy="dynamic",
    )
    reviewed_claims = db.relationship(
        "Claim",
        back_populates="reviewed_by",
        foreign_keys="Claim.reviewed_by_id",
        lazy="dynamic",
    )
    repairs_handled = db.relationship(
        "Repair",
        back_populates="agent",
        foreign_keys="Repair.agent_id",
        lazy="dynamic",
    )

    def set_password(self, password: str) -> None:
        """Hash and store the user's password securely."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify a plaintext password against the stored hash."""
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self) -> bool:
        """Flask-Login active flag."""
        return self.is_active_account

    @property
    def is_admin(self) -> bool:
        """Return True if the user holds the Admin role."""
        return self.role == self.ROLE_ADMIN

    @property
    def can_manage_claim_status(self) -> bool:
        """Return True if the user is an Admin or an authorized Service Agent."""
        return self.is_admin or bool(self.can_approve_claims)

    @property
    def role_label(self) -> str:
        """Human-readable role label."""
        return "Administrator" if self.is_admin else "Service Agent"

    def __repr__(self) -> str:
        return f"<User {self.email} ({self.role})>"


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    """Reload a user object from the user ID stored in the session."""
    if not user_id or not user_id.isdigit():
        return None
    return db.session.get(User, int(user_id))


class Product(db.Model):
    """Registered customer/service-center product asset."""

    __tablename__ = "products"

    CATEGORIES = [
        "Laptop & Computing",
        "Smartphone & Tablet",
        "Home Appliance",
        "Audio & Display",
        "Networking & IoT",
        "Power & Industrial",
        "Other",
    ]

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    serial_number = db.Column(db.String(100), unique=True, nullable=False, index=True)
    brand = db.Column(db.String(100), nullable=False, index=True)
    category = db.Column(db.String(80), nullable=False, index=True)
    purchase_date = db.Column(db.Date, nullable=False)
    customer_name = db.Column(db.String(120), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    receipt_filename = db.Column(db.String(255), nullable=True)
    receipt_original_name = db.Column(db.String(255), nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    created_by = db.relationship("User", back_populates="products_created")
    warranties = db.relationship(
        "Warranty",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="Warranty.expiry_date.desc()",
    )
    claims = db.relationship(
        "Claim",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="Claim.submission_date.desc(), Claim.id.desc()",
    )
    repairs = db.relationship(
        "Repair",
        back_populates="product",
        cascade="all, delete-orphan",
        order_by="Repair.repair_date.desc(), Repair.id.desc()",
    )

    @property
    def active_warranty(self):
        """Return the currently active warranty with the latest expiry, if any."""
        active = [w for w in self.warranties if w.is_active]
        if active:
            return max(active, key=lambda w: w.expiry_date)
        return None

    @property
    def latest_warranty(self):
        """Return the active warranty or the most recent warranty attached."""
        if self.active_warranty:
            return self.active_warranty
        if self.warranties:
            return max(self.warranties, key=lambda w: w.expiry_date)
        return None

    @property
    def warranty_status(self) -> str:
        """Return 'Active', 'Upcoming', 'Expired', or 'Uninsured'."""
        if self.active_warranty:
            return "Active"
        if any(w.status == "Upcoming" for w in self.warranties):
            return "Upcoming"
        if self.warranties:
            return "Expired"
        return "No Warranty"

    def to_dict(self) -> dict:
        """Serialize product metadata for JSON API responses."""
        return {
            "id": self.id,
            "name": self.name,
            "serial_number": self.serial_number,
            "brand": self.brand,
            "category": self.category,
            "purchase_date": self.purchase_date.isoformat(),
            "customer_name": self.customer_name,
            "warranty_status": self.warranty_status,
            "has_receipt": bool(self.receipt_filename),
            "claims_count": len(self.claims),
            "repairs_count": len(self.repairs),
        }

    def __repr__(self) -> str:
        return f"<Product {self.serial_number} - {self.name}>"


class Warranty(db.Model):
    """Warranty coverage linked to a registered product."""

    __tablename__ = "warranties"

    COVERAGE_TYPES = [
        "Standard Manufacturer",
        "Extended Protection",
        "Parts & Labor",
        "Accidental Damage",
        "On-Site Enterprise",
    ]

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider = db.Column(db.String(120), nullable=False)
    coverage_type = db.Column(db.String(80), nullable=False)
    coverage_details = db.Column(db.Text, nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    expiry_date = db.Column(db.Date, nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    product = db.relationship("Product", back_populates="warranties")
    claims = db.relationship("Claim", back_populates="warranty")

    @property
    def status(self) -> str:
        """Automatically compute warranty status based on current date."""
        today = date.today()
        if today < self.start_date:
            return "Upcoming"
        if today <= self.expiry_date:
            return "Active"
        return "Expired"

    @property
    def is_active(self) -> bool:
        """Return True when warranty is currently in force."""
        return self.status == "Active"

    @property
    def days_remaining(self) -> int:
        """Number of days remaining until expiry (0 if expired)."""
        today = date.today()
        if today > self.expiry_date:
            return 0
        if today < self.start_date:
            return (self.expiry_date - self.start_date).days
        return (self.expiry_date - today).days

    def to_dict(self) -> dict:
        """Serialize warranty metadata for JSON API responses."""
        return {
            "id": self.id,
            "product_id": self.product_id,
            "product_name": self.product.name if self.product else None,
            "serial_number": self.product.serial_number if self.product else None,
            "provider": self.provider,
            "coverage_type": self.coverage_type,
            "start_date": self.start_date.isoformat(),
            "expiry_date": self.expiry_date.isoformat(),
            "status": self.status,
            "days_remaining": self.days_remaining,
        }

    def __repr__(self) -> str:
        return f"<Warranty {self.id} Product={self.product_id} ({self.status})>"


class Claim(db.Model):
    """Warranty claim record with status workflow and duplicate detection metadata."""

    __tablename__ = "claims"

    STATUS_PENDING = "Pending"
    STATUS_UNDER_REVIEW = "Under Review"
    STATUS_APPROVED = "Approved"
    STATUS_REJECTED = "Rejected"
    STATUS_RESOLVED = "Resolved"

    STATUS_CHOICES = [
        STATUS_PENDING,
        STATUS_UNDER_REVIEW,
        STATUS_APPROVED,
        STATUS_REJECTED,
        STATUS_RESOLVED,
    ]

    id = db.Column(db.Integer, primary_key=True)
    claim_number = db.Column(db.String(32), unique=True, nullable=False, index=True)
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    warranty_id = db.Column(
        db.Integer, db.ForeignKey("warranties.id", ondelete="SET NULL"), nullable=True, index=True
    )
    submitted_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    reviewed_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    issue_title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    submission_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    status = db.Column(db.String(30), nullable=False, default=STATUS_PENDING, index=True)
    resolution_notes = db.Column(db.Text, nullable=True)
    attachment_filename = db.Column(db.String(255), nullable=True)
    attachment_original_name = db.Column(db.String(255), nullable=True)

    is_potential_duplicate = db.Column(db.Boolean, nullable=False, default=False, index=True)
    duplicate_reason = db.Column(db.String(255), nullable=True)
    duplicate_of_id = db.Column(db.Integer, db.ForeignKey("claims.id"), nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    product = db.relationship("Product", back_populates="claims")
    warranty = db.relationship("Warranty", back_populates="claims")
    submitted_by = db.relationship(
        "User", back_populates="submitted_claims", foreign_keys=[submitted_by_id]
    )
    reviewed_by = db.relationship(
        "User", back_populates="reviewed_claims", foreign_keys=[reviewed_by_id]
    )
    duplicate_of = db.relationship("Claim", remote_side=[id], uselist=False)
    repairs = db.relationship(
        "Repair",
        back_populates="claim",
        cascade="all, delete-orphan",
        order_by="Repair.repair_date.desc()",
    )

    def to_dict(self) -> dict:
        """Serialize claim metadata for JSON API responses."""
        return {
            "id": self.id,
            "claim_number": self.claim_number,
            "product_id": self.product_id,
            "product_name": self.product.name if self.product else None,
            "serial_number": self.product.serial_number if self.product else None,
            "warranty_id": self.warranty_id,
            "issue_title": self.issue_title,
            "submission_date": self.submission_date.isoformat(),
            "status": self.status,
            "is_potential_duplicate": self.is_potential_duplicate,
            "duplicate_reason": self.duplicate_reason,
            "has_attachment": bool(self.attachment_filename),
        }

    def __repr__(self) -> str:
        return f"<Claim {self.claim_number} ({self.status})>"


class Repair(db.Model):
    """Service and repair history record linked to a product and optional claim."""

    __tablename__ = "repairs"

    STATUS_IN_PROGRESS = "In Progress"
    STATUS_PARTS_ORDERED = "Parts Ordered"
    STATUS_COMPLETED = "Completed"

    STATUS_CHOICES = [
        STATUS_COMPLETED,
        STATUS_IN_PROGRESS,
        STATUS_PARTS_ORDERED,
    ]

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    claim_id = db.Column(
        db.Integer, db.ForeignKey("claims.id", ondelete="SET NULL"), nullable=True, index=True
    )
    agent_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    service_agent_name = db.Column(db.String(120), nullable=False)
    repair_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    issue = db.Column(db.String(200), nullable=False)
    action_taken = db.Column(db.Text, nullable=False)
    cost = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    status = db.Column(db.String(30), nullable=False, default=STATUS_COMPLETED)
    invoice_filename = db.Column(db.String(255), nullable=True)
    invoice_original_name = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    product = db.relationship("Product", back_populates="repairs")
    claim = db.relationship("Claim", back_populates="repairs")
    agent = db.relationship("User", back_populates="repairs_handled")

    def to_dict(self) -> dict:
        """Serialize repair metadata for JSON API responses."""
        return {
            "id": self.id,
            "product_id": self.product_id,
            "product_name": self.product.name if self.product else None,
            "claim_id": self.claim_id,
            "claim_number": self.claim.claim_number if self.claim else None,
            "service_agent_name": self.service_agent_name,
            "repair_date": self.repair_date.isoformat(),
            "issue": self.issue,
            "status": self.status,
            "cost": float(self.cost),
            "has_invoice": bool(self.invoice_filename),
        }

    def __repr__(self) -> str:
        return f"<Repair {self.id} Product={self.product_id} (${self.cost})>"


class ActivityLog(db.Model):
    """Audit trail of recent system events for dashboard intelligence."""

    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.String(80), nullable=False)
    entity_type = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.Integer, nullable=True)
    details = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    user = db.relationship("User")

    def __repr__(self) -> str:
        return f"<ActivityLog {self.action}: {self.details}>"
