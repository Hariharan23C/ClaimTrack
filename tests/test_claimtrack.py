"""End-to-end automated tests for ClaimTrack."""

import io
import shutil
import tempfile
import unittest
from datetime import date, timedelta
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.models import Claim, Product, Repair, User, Warranty


class ClaimTrackTestCase(unittest.TestCase):
    """Comprehensive test suite covering auth, RBAC, CRUD, duplicate detection, and analytics."""

    def setUp(self):
        self.app = create_app("testing")
        self._tmp_uploads = tempfile.mkdtemp(prefix="claimtrack_test_uploads_")
        self.app.config["UPLOAD_FOLDER"] = self._tmp_uploads
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()
        shutil.rmtree(self._tmp_uploads, ignore_errors=True)

    def _register(self, name: str, email: str, password: str = "StrongPass123!"):
        return self.client.post(
            "/register",
            data={
                "full_name": name,
                "email": email,
                "password": password,
                "confirm_password": password,
            },
            follow_redirects=True,
        )

    def _login(self, email: str, password: str = "StrongPass123!"):
        return self.client.post(
            "/login",
            data={"email": email, "password": password},
            follow_redirects=True,
        )

    def _logout(self):
        return self.client.post("/logout", follow_redirects=True)

    def test_health_and_protected_routes_redirect(self):
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_json()["status"], "ok")

        for route in ("/dashboard", "/products/", "/warranties/", "/claims/", "/repairs/"):
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/login", resp.headers["Location"])

    def test_registration_hashing_login_logout_and_roles(self):
        # First user becomes Admin
        resp = self._register("Alice Admin", "alice@example.com")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Administrator", resp.data)

        alice = User.query.filter_by(email="alice@example.com").first()
        self.assertIsNotNone(alice)
        self.assertEqual(alice.role, User.ROLE_ADMIN)
        self.assertNotEqual(alice.password_hash, "StrongPass123!")
        self.assertTrue(alice.check_password("StrongPass123!"))

        # Second user becomes Service Agent
        self._register("Bob Agent", "bob@example.com")
        bob = User.query.filter_by(email="bob@example.com").first()
        self.assertEqual(bob.role, User.ROLE_AGENT)
        self.assertFalse(bob.can_manage_claim_status)

        # Login & Logout
        login_resp = self._login("bob@example.com")
        self.assertIn(b"Welcome back, Bob Agent", login_resp.data)

        logout_resp = self._logout()
        self.assertIn(b"signed out", logout_resp.data)

    def test_product_warranty_claim_duplicate_repair_and_rbac_workflow(self):
        self._register("Alice Admin", "alice@example.com")
        self._register("Bob Agent", "bob@example.com")
        self._login("bob@example.com")

        today = date.today()

        # 1. Create Product
        resp = self.client.post(
            "/products/new",
            data={
                "name": "MacBook Pro 14",
                "serial_number": "sn-apl-1001",
                "brand": "Apple",
                "category": "Laptop & Computing",
                "purchase_date": (today - timedelta(days=60)).isoformat(),
                "customer_name": "Acme Corp",
                "notes": "M3 Pro 18GB",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        product = Product.query.filter_by(serial_number="SN-APL-1001").first()
        self.assertIsNotNone(product)

        # Duplicate serial rejected
        dup_serial_resp = self.client.post(
            "/products/new",
            data={
                "name": "MacBook Pro 14 Duplicate",
                "serial_number": "SN-APL-1001",
                "brand": "Apple",
                "category": "Laptop & Computing",
                "purchase_date": today.isoformat(),
            },
        )
        self.assertIn(b"already registered", dup_serial_resp.data)

        # Edit Product
        edit_resp = self.client.post(
            f"/products/{product.id}/edit",
            data={
                "name": "MacBook Pro 14 M3",
                "serial_number": "SN-APL-1001",
                "brand": "Apple",
                "category": "Laptop & Computing",
                "purchase_date": (today - timedelta(days=60)).isoformat(),
                "customer_name": "Acme Corp Updated",
                "notes": "Updated notes",
            },
            follow_redirects=True,
        )
        self.assertIn(b"MacBook Pro 14 M3", edit_resp.data)

        # 2. Link Active and Expired Warranties
        w_active_resp = self.client.post(
            "/warranties/new",
            data={
                "product_id": product.id,
                "provider": "AppleCare+",
                "coverage_type": "Accidental Damage",
                "start_date": (today - timedelta(days=60)).isoformat(),
                "expiry_date": (today + timedelta(days=300)).isoformat(),
                "coverage_details": "Full hardware and battery replacement.",
            },
            follow_redirects=True,
        )
        self.assertEqual(w_active_resp.status_code, 200)
        self.assertIn(b"Active", w_active_resp.data)

        # Invalid warranty date range rejected
        bad_warranty = self.client.post(
            "/warranties/new",
            data={
                "product_id": product.id,
                "provider": "Bad Care",
                "coverage_type": "Parts & Labor",
                "start_date": today.isoformat(),
                "expiry_date": (today - timedelta(days=1)).isoformat(),
                "coverage_details": "Invalid date test.",
            },
        )
        self.assertIn(b"Expiry date must be on or after", bad_warranty.data)

        # Search and filter products
        search_resp = self.client.get("/products/?q=SN-APL-1001&warranty=Active")
        self.assertIn(b"MacBook Pro 14 M3", search_resp.data)

        # 3. Submit Claim & Trigger Duplicate Detection
        c1_resp = self.client.post(
            "/claims/new",
            data={
                "product_id": product.id,
                "warranty_id": 0,
                "issue_title": "Display backlight flicker",
                "submission_date": (today - timedelta(days=2)).isoformat(),
                "description": "Screen backlight flickers when brightness drops below 30 percent.",
            },
            follow_redirects=True,
        )
        self.assertEqual(c1_resp.status_code, 200)
        claim1 = Claim.query.first()
        self.assertIsNotNone(claim1)
        self.assertTrue(claim1.claim_number.startswith("CLM-"))
        self.assertIsNotNone(claim1.warranty_id)
        self.assertFalse(claim1.is_potential_duplicate)

        # Submit duplicate claim on same product
        c2_resp = self.client.post(
            "/claims/new",
            data={
                "product_id": product.id,
                "warranty_id": 0,
                "issue_title": "Screen backlight flickering issue",
                "submission_date": today.isoformat(),
                "description": "Customer reported display backlight flicker again at low brightness.",
            },
            follow_redirects=True,
        )
        self.assertEqual(c2_resp.status_code, 200)
        self.assertIn(b"Potential Duplicate Claim Flagged", c2_resp.data)
        claim2 = Claim.query.order_by(Claim.id.desc()).first()
        self.assertTrue(claim2.is_potential_duplicate)
        self.assertEqual(claim2.duplicate_of_id, claim1.id)

        # 4. RBAC Enforcement: Unauthorized Agent cannot update claim status or delete
        status_attempt = self.client.post(
            f"/claims/{claim1.id}/status",
            data={"status": Claim.STATUS_APPROVED, "resolution_notes": "Attempt"},
        )
        self.assertEqual(status_attempt.status_code, 403)

        delete_attempt = self.client.post(
            f"/products/{product.id}/delete", follow_redirects=True
        )
        self.assertIn(b"Administrator privileges are required", delete_attempt.data)
        self.assertIsNotNone(db.session.get(Product, product.id))

        # 5. Switch to Admin: update claim status & authorize agent
        self._logout()
        self._login("alice@example.com")

        approve_resp = self.client.post(
            f"/claims/{claim1.id}/status",
            data={
                "status": Claim.STATUS_APPROVED,
                "resolution_notes": "Approved for display panel replacement.",
            },
            follow_redirects=True,
        )
        self.assertEqual(approve_resp.status_code, 200)
        self.assertIn(b"Approved", approve_resp.data)

        # Authorize Bob for claim review
        bob = User.query.filter_by(email="bob@example.com").first()
        self.client.post(f"/users/{bob.id}/toggle-approval", follow_redirects=True)
        db.session.refresh(bob)
        self.assertTrue(bob.can_manage_claim_status)

        # 6. Log Repair linked to Product & Claim
        repair_resp = self.client.post(
            "/repairs/new",
            data={
                "product_id": product.id,
                "claim_id": claim1.id,
                "service_agent_name": "Alice Admin",
                "repair_date": today.isoformat(),
                "status": Repair.STATUS_COMPLETED,
                "issue": "Faulty display eDP flex cable",
                "action_taken": "Replaced display assembly and verified calibration.",
                "cost": "0.00",
            },
            follow_redirects=True,
        )
        self.assertEqual(repair_resp.status_code, 200)
        repair = Repair.query.first()
        self.assertIsNotNone(repair)
        self.assertEqual(repair.cost, Decimal("0.00"))

        # 7. Dashboard, Detail/Edit views, Profile, Team & Analytics JSON
        for url in (
            "/",
            "/dashboard",
            "/profile",
            "/products/",
            f"/products/{product.id}",
            f"/products/{product.id}/edit",
            "/warranties/",
            f"/warranties/{claim1.warranty_id}",
            f"/warranties/{claim1.warranty_id}/edit",
            "/claims/",
            f"/claims/{claim1.id}",
            f"/claims/{claim2.id}",
            "/repairs/",
            f"/repairs/{repair.id}/edit",
            "/users/",
        ):
            r = self.client.get(url, follow_redirects=True)
            self.assertEqual(r.status_code, 200, f"Failed GET {url}")

        dash_resp = self.client.get("/dashboard")
        self.assertIn(b"MacBook Pro 14 M3", dash_resp.data)

        # Edit repair & warranty
        rep_edit = self.client.post(
            f"/repairs/{repair.id}/edit",
            data={
                "product_id": product.id,
                "claim_id": claim1.id,
                "service_agent_name": "Alice Admin",
                "repair_date": today.isoformat(),
                "status": Repair.STATUS_COMPLETED,
                "issue": "Faulty display eDP flex cable",
                "action_taken": "Replaced display assembly and calibrated panel.",
                "cost": "25.00",
            },
            follow_redirects=True,
        )
        self.assertEqual(rep_edit.status_code, 200)
        self.assertIn(b"$25.00", rep_edit.data)

        analytics = self.client.get("/dashboard/api/analytics").get_json()
        self.assertEqual(analytics["warranty_status"]["values"], [1, 0, 0])
        self.assertEqual(sum(analytics["claims_status"]["values"]), 2)
        self.assertEqual(analytics["categories"]["values"], [1])

        # 404 page renders cleanly
        not_found = self.client.get("/nonexistent-page")
        self.assertEqual(not_found.status_code, 404)

        # 8. REST JSON APIs, CSV exports, file upload/download & password change
        self._logout()
        unauth_api = self.client.get("/api/products")
        self.assertEqual(unauth_api.status_code, 401)
        self.assertIn("error", unauth_api.get_json())

        self._login("alice@example.com")
        api_products = self.client.get("/api/products").get_json()
        self.assertEqual(api_products["count"], 1)

        api_deps = self.client.get(f"/api/products/{product.id}/dependencies").get_json()
        self.assertEqual(len(api_deps["warranties"]), 1)
        self.assertEqual(len(api_deps["claims"]), 2)

        dup_check = self.client.post(
            "/api/claims/check-duplicate",
            json={
                "product_id": product.id,
                "issue_title": "Display backlight flicker",
                "description": "Screen backlight flickers again",
                "submission_date": today.isoformat(),
            },
        ).get_json()
        self.assertTrue(dup_check["is_duplicate"])

        summary = self.client.get("/api/dashboard/summary").get_json()
        self.assertEqual(summary["kpis"]["total_products"], 1)
        self.assertEqual(summary["kpis"]["total_claims"], 2)

        for res in ("products", "claims", "repairs"):
            csv_resp = self.client.get(f"/export/{res}.csv")
            self.assertEqual(csv_resp.status_code, 200)
            self.assertIn("text/csv", csv_resp.content_type)

        # File upload on product & authenticated download
        upload_resp = self.client.post(
            f"/products/{product.id}/edit",
            data={
                "name": "MacBook Pro 14 M3",
                "serial_number": "SN-APL-1001",
                "brand": "Apple",
                "category": "Laptop & Computing",
                "purchase_date": (today - timedelta(days=60)).isoformat(),
                "receipt_file": (io.BytesIO(b"%PDF-1.4 receipt"), "receipt.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(upload_resp.status_code, 200)
        file_dl = self.client.get(f"/files/product/{product.id}")
        self.assertEqual(file_dl.status_code, 200)
        self.assertEqual(file_dl.data, b"%PDF-1.4 receipt")
        file_dl.close()

        # Password change
        pw_resp = self.client.post(
            "/profile",
            data={
                "current_password": "StrongPass123!",
                "new_password": "NewStrongPass456!",
                "confirm_new_password": "NewStrongPass456!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"password has been updated", pw_resp.data)

        # 9. Admin can delete product (cascades cleanly)
        del_resp = self.client.post(
            f"/products/{product.id}/delete", follow_redirects=True
        )
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(Product.query.count(), 0)
        self.assertEqual(Claim.query.count(), 0)
        self.assertEqual(Repair.query.count(), 0)

    def test_warranty_auto_expired_and_upcoming_status(self):
        self._register("Alice Admin", "alice@example.com")
        self._login("alice@example.com")
        today = date.today()

        p = Product(
            name="Router Pro",
            serial_number="SN-NET-55",
            brand="Ubiquiti",
            category="Networking & IoT",
            purchase_date=today - timedelta(days=400),
        )
        db.session.add(p)
        db.session.flush()

        w_exp = Warranty(
            product_id=p.id,
            provider="Ubiquiti",
            coverage_type="Standard Manufacturer",
            coverage_details="1 year hardware",
            start_date=today - timedelta(days=400),
            expiry_date=today - timedelta(days=35),
        )
        w_up = Warranty(
            product_id=p.id,
            provider="Extended Care",
            coverage_type="Extended Protection",
            coverage_details="Starts next month",
            start_date=today + timedelta(days=10),
            expiry_date=today + timedelta(days=375),
        )
        db.session.add_all([w_exp, w_up])
        db.session.commit()

        self.assertEqual(w_exp.status, "Expired")
        self.assertFalse(w_exp.is_active)
        self.assertEqual(w_exp.days_remaining, 0)
        self.assertEqual(w_up.status, "Upcoming")

    def test_cli_seed_demo_command(self):
        self._register("Alice Admin", "alice@example.com")
        runner = self.app.test_cli_runner()
        result = runner.invoke(args=["seed-demo"])
        self.assertEqual(result.exit_code, 0)
        self.assertIn("Demo dataset seeded successfully", result.output)
        self.assertEqual(Product.query.count(), 4)
        self.assertEqual(Warranty.query.count(), 4)
        self.assertEqual(Claim.query.count(), 4)
        self.assertEqual(Repair.query.count(), 2)
        self.assertEqual(Claim.query.filter_by(is_potential_duplicate=True).count(), 1)

    def test_csrf_protection_enforced_when_enabled(self):
        csrf_app = create_app("development")
        csrf_app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        csrf_app.config["TESTING"] = True
        csrf_app.config["WTF_CSRF_ENABLED"] = True
        client = csrf_app.test_client()

        with csrf_app.app_context():
            db.create_all()
            resp = client.post(
                "/register",
                data={
                    "full_name": "No CSRF",
                    "email": "nocsrf@example.com",
                    "password": "Password123!",
                    "confirm_password": "Password123!",
                },
            )
            self.assertEqual(resp.status_code, 400)
            db.session.remove()
            db.drop_all()


if __name__ == "__main__":
    unittest.main()
