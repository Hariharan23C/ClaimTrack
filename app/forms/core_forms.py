"""Core domain forms for Products, Warranties, Claims, and Repairs."""

from datetime import date
from decimal import Decimal

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    DateField,
    DecimalField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    InputRequired,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)

from app.models import Claim, Product, Repair, Warranty


class ProductForm(FlaskForm):
    """Form to register or update a product."""

    name = StringField(
        "Product Name",
        validators=[DataRequired(), Length(min=2, max=150)],
        render_kw={"placeholder": "e.g., ThinkPad X1 Carbon Gen 12"},
    )
    serial_number = StringField(
        "Serial Number",
        validators=[DataRequired(), Length(min=3, max=100)],
        render_kw={"placeholder": "e.g., SN-LNV-884210"},
    )
    brand = StringField(
        "Brand / Manufacturer",
        validators=[DataRequired(), Length(min=2, max=100)],
        render_kw={"placeholder": "e.g., Lenovo"},
    )
    category = SelectField(
        "Category",
        choices=[(c, c) for c in Product.CATEGORIES],
        validators=[DataRequired()],
    )
    purchase_date = DateField(
        "Purchase Date",
        default=date.today,
        validators=[DataRequired()],
    )
    customer_name = StringField(
        "Customer / Owner Name",
        validators=[Optional(), Length(max=120)],
        render_kw={"placeholder": "Optional owner or department"},
    )
    notes = TextAreaField(
        "Asset Notes",
        validators=[Optional(), Length(max=1000)],
        render_kw={"rows": 3, "placeholder": "Hardware configuration, SKU, or intake notes"},
    )
    receipt_file = FileField(
        "Purchase Receipt / Invoice (Optional)",
        validators=[
            Optional(),
            FileAllowed(["pdf", "png", "jpg", "jpeg"], "Allowed formats: PDF, PNG, JPG."),
        ],
    )
    submit = SubmitField("Save Product")

    def __init__(self, product_id: int | None = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.product_id = product_id

    def validate_serial_number(self, field):
        """Ensure serial numbers remain unique across products."""
        normalized = field.data.strip().upper()
        existing = Product.query.filter_by(serial_number=normalized).first()
        if existing and existing.id != self.product_id:
            raise ValidationError("A product with this serial number is already registered.")

    def validate_purchase_date(self, field):
        """Prevent future purchase dates."""
        if field.data and field.data > date.today():
            raise ValidationError("Purchase date cannot be in the future.")


class WarrantyForm(FlaskForm):
    """Form to link or edit warranty coverage for a product."""

    product_id = SelectField(
        "Product",
        coerce=int,
        validators=[DataRequired(message="Please select a product.")],
    )
    provider = StringField(
        "Warranty Provider",
        validators=[DataRequired(), Length(min=2, max=120)],
        render_kw={"placeholder": "e.g., Manufacturer Care / AppleCare+"},
    )
    coverage_type = SelectField(
        "Coverage Type",
        choices=[(c, c) for c in Warranty.COVERAGE_TYPES],
        validators=[DataRequired()],
    )
    start_date = DateField(
        "Start Date",
        default=date.today,
        validators=[DataRequired()],
    )
    expiry_date = DateField(
        "Expiry Date",
        validators=[DataRequired()],
    )
    coverage_details = TextAreaField(
        "Coverage Terms & Details",
        validators=[DataRequired(), Length(min=5, max=2000)],
        render_kw={
            "rows": 3,
            "placeholder": "Describe covered parts, labor, SLA turnaround, or exclusions...",
        },
    )
    submit = SubmitField("Save Warranty")

    def validate_expiry_date(self, field):
        """Ensure warranty expiry date is on or after start date."""
        if self.start_date.data and field.data and field.data < self.start_date.data:
            raise ValidationError("Expiry date must be on or after the warranty start date.")


class ClaimForm(FlaskForm):
    """Form to submit a warranty claim."""

    product_id = SelectField(
        "Product",
        coerce=int,
        validators=[DataRequired(message="Please select a registered product.")],
    )
    warranty_id = SelectField(
        "Linked Warranty (Optional)",
        coerce=int,
        validators=[Optional()],
    )
    issue_title = StringField(
        "Issue Summary",
        validators=[DataRequired(), Length(min=4, max=150)],
        render_kw={"placeholder": "e.g., Battery swelling / USB-C port failure"},
    )
    submission_date = DateField(
        "Submission Date",
        default=date.today,
        validators=[DataRequired()],
    )
    description = TextAreaField(
        "Detailed Fault Description",
        validators=[DataRequired(), Length(min=10, max=3000)],
        render_kw={
            "rows": 4,
            "placeholder": "Include symptoms, error codes, diagnostics, and customer observations...",
        },
    )
    attachment_file = FileField(
        "Supporting Evidence / Photo / Document (Optional)",
        validators=[
            Optional(),
            FileAllowed(["pdf", "png", "jpg", "jpeg"], "Allowed formats: PDF, PNG, JPG."),
        ],
    )
    submit = SubmitField("Submit Claim")

    def validate_submission_date(self, field):
        """Prevent future claim submission dates."""
        if field.data and field.data > date.today():
            raise ValidationError("Submission date cannot be in the future.")


class ClaimStatusForm(FlaskForm):
    """Form for Admin or authorized Service Agent to update claim status."""

    status = SelectField(
        "Claim Status",
        choices=[(s, s) for s in Claim.STATUS_CHOICES],
        validators=[DataRequired()],
    )
    resolution_notes = TextAreaField(
        "Reviewer / Resolution Notes",
        validators=[Optional(), Length(max=2000)],
        render_kw={
            "rows": 3,
            "placeholder": "Explain approval rationale, rejection reason, or resolution summary...",
        },
    )
    submit = SubmitField("Update Status")


class RepairForm(FlaskForm):
    """Form to log or update a service and repair record."""

    product_id = SelectField(
        "Product",
        coerce=int,
        validators=[DataRequired(message="Please select a product.")],
    )
    claim_id = SelectField(
        "Linked Claim (Optional)",
        coerce=int,
        validators=[Optional()],
    )
    service_agent_name = StringField(
        "Service Agent / Technician",
        validators=[DataRequired(), Length(min=2, max=120)],
        render_kw={"placeholder": "Technician handling the repair"},
    )
    repair_date = DateField(
        "Repair Date",
        default=date.today,
        validators=[DataRequired()],
    )
    status = SelectField(
        "Repair Status",
        choices=[(s, s) for s in Repair.STATUS_CHOICES],
        validators=[DataRequired()],
    )
    issue = StringField(
        "Diagnosed Issue",
        validators=[DataRequired(), Length(min=3, max=200)],
        render_kw={"placeholder": "e.g., Faulty logic board power rail"},
    )
    action_taken = TextAreaField(
        "Action Taken & Parts Replaced",
        validators=[DataRequired(), Length(min=5, max=2000)],
        render_kw={
            "rows": 3,
            "placeholder": "Describe diagnostics, parts replaced, firmware updates, and QA tests...",
        },
    )
    cost = DecimalField(
        "Service Cost ($)",
        places=2,
        default=Decimal("0.00"),
        validators=[
            InputRequired(message="Enter 0.00 if covered under warranty."),
            NumberRange(min=0, max=1000000, message="Cost must be 0 or greater."),
        ],
    )
    invoice_file = FileField(
        "Service Invoice / Job Sheet (Optional)",
        validators=[
            Optional(),
            FileAllowed(["pdf", "png", "jpg", "jpeg"], "Allowed formats: PDF, PNG, JPG."),
        ],
    )
    submit = SubmitField("Save Repair Record")

    def validate_repair_date(self, field):
        """Prevent future repair dates."""
        if field.data and field.data > date.today():
            raise ValidationError("Repair date cannot be in the future.")
