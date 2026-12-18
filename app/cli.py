"""Flask CLI commands for database initialization, admin creation, and sample seeding."""

from datetime import date, timedelta
from decimal import Decimal

import click
from flask import Flask

from app.extensions import db
from app.models import Claim, Product, Repair, User, Warranty
from app.services.claim_service import (
    detect_duplicate_claim,
    generate_claim_number,
    log_activity,
)


def register_cli_commands(app: Flask) -> None:
    """Attach ClaimTrack management commands to the Flask CLI."""

    @app.cli.command("init-db")
    def init_db_command():
        """Create all database tables."""
        db.create_all()
        click.echo("Database tables initialized successfully.")

    @app.cli.command("create-admin")
    @click.option("--name", prompt="Administrator full name", help="Full name of the admin user.")
    @click.option("--email", prompt="Administrator email", help="Email address for login.")
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="Account password (minimum 8 characters).",
    )
    def create_admin_command(name: str, email: str, password: str):
        """Create an Administrator account without hardcoded credentials."""
        db.create_all()
        normalized_email = email.strip().lower()
        if len(password) < 8:
            raise click.ClickException("Password must be at least 8 characters long.")
        if User.query.filter_by(email=normalized_email).first():
            raise click.ClickException(f"A user with email '{normalized_email}' already exists.")

        admin = User(
            full_name=name.strip(),
            email=normalized_email,
            role=User.ROLE_ADMIN,
            can_approve_claims=True,
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.flush()
        log_activity(
            user_id=admin.id,
            action="Admin Created",
            entity_type="user",
            entity_id=admin.id,
            details=f"Created administrator account {admin.email} via CLI.",
        )
        db.session.commit()
        click.echo(f"Administrator '{admin.full_name}' ({admin.email}) created.")

    @app.cli.command("seed-demo")
    def seed_demo_command():
        """Populate realistic sample products, warranties, claims, and repairs."""
        db.create_all()

        if Product.query.count() > 0:
            click.echo("Database already contains products; skipping demo seed.")
            return

        actor = User.query.order_by(User.id.asc()).first()
        if not actor:
            raise click.ClickException(
                "No users found. Register an account in the browser or run 'flask create-admin' first."
            )

        today = date.today()

        p1 = Product(
            name="ThinkPad X1 Carbon Gen 12",
            serial_number="SN-LNV-90412",
            brand="Lenovo",
            category="Laptop & Computing",
            purchase_date=today - timedelta(days=210),
            customer_name="Northwind Logistics",
            notes="32GB RAM, 1TB NVMe, corporate fleet unit.",
            created_by_id=actor.id,
        )
        p2 = Product(
            name="Galaxy S24 Ultra",
            serial_number="SN-SAM-77318",
            brand="Samsung",
            category="Smartphone & Tablet",
            purchase_date=today - timedelta(days=430),
            customer_name="Priya Nair",
            notes="256GB Titanium Gray.",
            created_by_id=actor.id,
        )
        p3 = Product(
            name="ProArt PA279CRV 4K Monitor",
            serial_number="SN-ASU-55109",
            brand="ASUS",
            category="Audio & Display",
            purchase_date=today - timedelta(days=95),
            customer_name="Studio Horizon",
            notes="Color-calibrated workstation display.",
            created_by_id=actor.id,
        )
        p4 = Product(
            name="Dyson V15 Detect Cordless",
            serial_number="SN-DYS-33821",
            brand="Dyson",
            category="Home Appliance",
            purchase_date=today - timedelta(days=780),
            customer_name="Marcus Vance",
            notes="Battery & cyclone assembly.",
            created_by_id=actor.id,
        )
        db.session.add_all([p1, p2, p3, p4])
        db.session.flush()

        w1 = Warranty(
            product_id=p1.id,
            provider="Lenovo Premier Support",
            coverage_type="On-Site Enterprise",
            coverage_details="Next-business-day on-site parts & labor coverage.",
            start_date=p1.purchase_date,
            expiry_date=today + timedelta(days=520),
        )
        w2 = Warranty(
            product_id=p2.id,
            provider="Samsung Care+",
            coverage_type="Accidental Damage",
            coverage_details="Covers screen replacement, battery defects, and liquid ingress.",
            start_date=p2.purchase_date,
            expiry_date=today + timedelta(days=18),
        )
        w3 = Warranty(
            product_id=p3.id,
            provider="ASUS Rapid Replacement",
            coverage_type="Standard Manufacturer",
            coverage_details="3-year zero-bright-dot panel and power board replacement.",
            start_date=p3.purchase_date,
            expiry_date=today + timedelta(days=995),
        )
        w4 = Warranty(
            product_id=p4.id,
            provider="Dyson Standard Guarantee",
            coverage_type="Parts & Labor",
            coverage_details="2-year parts and labor coverage excluding consumables.",
            start_date=p4.purchase_date,
            expiry_date=today - timedelta(days=50),
        )
        db.session.add_all([w1, w2, w3, w4])
        db.session.flush()

        c1 = Claim(
            claim_number=generate_claim_number(today - timedelta(days=14)),
            product_id=p1.id,
            warranty_id=w1.id,
            submitted_by_id=actor.id,
            reviewed_by_id=actor.id,
            issue_title="USB-C Thunderbolt port intermittent charging",
            description="Primary USB-C port drops power delivery under load during dock connection.",
            submission_date=today - timedelta(days=14),
            status=Claim.STATUS_APPROVED,
            resolution_notes="Verified under Lenovo Premier Support; system board replacement authorized.",
        )
        c2 = Claim(
            claim_number=generate_claim_number(today - timedelta(days=5)),
            product_id=p2.id,
            warranty_id=w2.id,
            submitted_by_id=actor.id,
            issue_title="OLED display vertical green line",
            description="Single vertical pixel line appeared after firmware update without physical impact.",
            submission_date=today - timedelta(days=5),
            status=Claim.STATUS_UNDER_REVIEW,
        )
        c3 = Claim(
            claim_number=generate_claim_number(today - timedelta(days=40)),
            product_id=p4.id,
            warranty_id=w4.id,
            submitted_by_id=actor.id,
            reviewed_by_id=actor.id,
            issue_title="Trigger assembly cracked",
            description="Plastic trigger no longer engages motor reliably.",
            submission_date=today - timedelta(days=40),
            status=Claim.STATUS_REJECTED,
            resolution_notes="Warranty expired prior to claim submission; quoted out-of-warranty repair.",
        )
        db.session.add_all([c1, c2, c3])
        db.session.flush()

        # Create a 4th claim that legitimately triggers duplicate detection on p2
        c4_date = today - timedelta(days=1)
        is_dup, dup_reason, dup_of_id = detect_duplicate_claim(
            product_id=p2.id,
            issue_title="OLED screen green vertical line",
            description="Customer re-submitted OLED display vertical line issue for review.",
            submission_date=c4_date,
        )
        c4 = Claim(
            claim_number=generate_claim_number(c4_date),
            product_id=p2.id,
            warranty_id=w2.id,
            submitted_by_id=actor.id,
            issue_title="OLED screen green vertical line",
            description="Customer re-submitted OLED display vertical line issue for review.",
            submission_date=c4_date,
            status=Claim.STATUS_PENDING,
            is_potential_duplicate=is_dup,
            duplicate_reason=dup_reason,
            duplicate_of_id=dup_of_id,
        )
        db.session.add(c4)
        db.session.flush()

        r1 = Repair(
            product_id=p1.id,
            claim_id=c1.id,
            agent_id=actor.id,
            service_agent_name=actor.full_name,
            repair_date=today - timedelta(days=10),
            status=Repair.STATUS_COMPLETED,
            issue="Faulty USB-C PD controller on system board",
            action_taken="Replaced motherboard assembly, updated BIOS v1.18, ran 2-hour USB-C load test.",
            cost=Decimal("0.00"),
        )
        r2 = Repair(
            product_id=p4.id,
            claim_id=c3.id,
            agent_id=actor.id,
            service_agent_name=actor.full_name,
            repair_date=today - timedelta(days=34),
            status=Repair.STATUS_COMPLETED,
            issue="Cracked switch trigger assembly",
            action_taken="Replaced main handle trigger unit and cleaned intake filter.",
            cost=Decimal("89.50"),
        )
        db.session.add_all([r1, r2])

        log_activity(
            user_id=actor.id,
            action="Demo Data Seeded",
            entity_type="product",
            entity_id=p1.id,
            details="Seeded 4 products, 4 warranties, 4 claims, and 2 repair logs.",
        )
        db.session.commit()
        click.echo("Demo dataset seeded successfully.")
