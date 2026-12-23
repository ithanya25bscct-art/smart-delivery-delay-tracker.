from datetime import date, timedelta
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

from backend.main import create_app


TEST_USER = {
    "name": "Delivery Test User",
    "email": "delivery-test@example.com",
    "password": "TestDeliveryPass123!",
    "password_confirmation": "TestDeliveryPass123!",
}


def make_client(tmp_path: Path) -> TestClient:
    app = create_app(tmp_path / "test-deliveries.db")
    return TestClient(app)


def login_test_user(client: TestClient) -> None:
    registered = client.post("/api/auth/register", json=TEST_USER)
    assert registered.status_code in {201, 409}
    login = client.post(
        "/api/auth/login",
        json={"email": TEST_USER["email"], "password": TEST_USER["password"]},
    )
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = client.cookies["sdt_csrf"]


def test_dashboard_starts_empty_without_invented_orders(tmp_path):
    with make_client(tmp_path) as client:
        login_test_user(client)
        response = client.get("/api/dashboard")

    assert response.status_code == 200
    dashboard = response.json()
    assert dashboard["counts"] == {
        "delayed": 0,
        "pending": 0,
        "shipped": 0,
        "delivered": 0,
        "cancelled": 0,
        "delivered_today": 0,
        "on_time": 0,
        "total": 0,
    }
    assert len(dashboard["performance"]) == 7
    assert dashboard["attention"] == []


def test_create_update_and_persist_delivery(tmp_path):
    payload = {
        "tracking_number": "TEST-100",
        "product_name": "Wireless headphones",
        "shopping_platform": "Amazon",
        "product_category": "Electronics",
        "order_date": (date.today() - timedelta(days=3)).isoformat(),
        "recipient": "Test Recipient",
        "destination": "Test City",
        "carrier": "Test Carrier",
        "eta": (date.today() + timedelta(days=2)).isoformat(),
        "order_notes": "Leave package at the front desk.",
        "status": "shipped",
    }
    with make_client(tmp_path) as client:
        login_test_user(client)
        created = client.post("/api/deliveries", json=payload)
        product_search = client.get("/api/deliveries", params={"search": "electronics"})
        duplicate = client.post("/api/deliveries", json=payload)
        completed = client.patch(
            "/api/deliveries/TEST-100/status",
            json={"status": "delivered"},
        )

    with sqlite3.connect(tmp_path / "test-deliveries.db") as connection:
        stored_order = connection.execute(
            """
            SELECT tracking_number, product_name, shopping_platform, product_category,
                   order_date, eta, delivered_at, order_notes
            FROM deliveries WHERE tracking_number = ?
            """,
            ("TEST-100",),
        ).fetchone()

    with make_client(tmp_path) as restarted_client:
        login_test_user(restarted_client)
        persisted = restarted_client.get("/api/deliveries/TEST-100")

    assert created.status_code == 201
    assert created.json()["tracking_number"] == "TEST-100"
    assert created.json()["product_name"] == "Wireless headphones"
    assert created.json()["shopping_platform"] == "Amazon"
    assert created.json()["product_category"] == "Electronics"
    assert created.json()["order_date"] == payload["order_date"]
    assert created.json()["expected_delivery_date"] == payload["eta"]
    assert created.json()["actual_delivery_date"] is None
    assert created.json()["order_notes"] == payload["order_notes"]
    assert len(product_search.json()) == 1
    assert product_search.json()[0]["tracking_number"] == "TEST-100"
    assert duplicate.status_code == 409
    assert completed.json()["status"] == "delivered"
    assert stored_order == (
        "TEST-100",
        "Wireless headphones",
        "Amazon",
        "Electronics",
        payload["order_date"],
        payload["eta"],
        date.today().isoformat(),
        payload["order_notes"],
    )
    assert persisted.json()["delivered_at"] == date.today().isoformat()
    assert persisted.json()["product_name"] == "Wireless headphones"
    assert persisted.json()["shopping_platform"] == "Amazon"
    assert persisted.json()["product_category"] == "Electronics"
    assert persisted.json()["order_date"] == payload["order_date"]
    assert persisted.json()["actual_delivery_date"] == date.today().isoformat()
    assert persisted.json()["order_notes"] == payload["order_notes"]


def test_order_can_be_viewed_searched_edited_and_renamed(tmp_path: Path) -> None:
    original = {
        "tracking_number": "ORDER-EDIT-100",
        "product_name": "Desk lamp",
        "shopping_platform": "Target",
        "product_category": "Home & Kitchen",
        "order_date": date.today().isoformat(),
        "recipient": "Edit Test Recipient",
        "destination": "Test City",
        "carrier": "UPS",
        "eta": (date.today() + timedelta(days=4)).isoformat(),
        "order_notes": "Original notes.",
        "status": "shipped",
    }
    competing = {
        **original,
        "tracking_number": "ORDER-EDIT-200",
        "product_name": "Spare lamp",
    }
    update = {
        **original,
        "tracking_number": "ORDER-EDIT-UPDATED",
        "product_name": "Updated desk lamp",
        "shopping_platform": "Etsy",
        "product_category": "Lighting",
        "order_date": (date.today() - timedelta(days=2)).isoformat(),
        "eta": (date.today() + timedelta(days=5)).isoformat(),
        "actual_delivery_date": (date.today() - timedelta(days=1)).isoformat(),
        "order_notes": "Updated order notes.",
        "status": "shipped",
    }

    with make_client(tmp_path) as client:
        unauthenticated = client.put("/api/deliveries/ORDER-EDIT-100", json=update)
        login_test_user(client)
        client.headers.pop("X-CSRF-Token")
        missing_csrf = client.put("/api/deliveries/ORDER-EDIT-100", json=update)
        client.headers["X-CSRF-Token"] = client.cookies["sdt_csrf"]
        created = client.post("/api/deliveries", json=original)
        other_order = client.post("/api/deliveries", json=competing)
        viewed = client.get("/api/deliveries/ORDER-EDIT-100")
        updated = client.put("/api/deliveries/ORDER-EDIT-100", json=update)
        cleared_actual_date = client.put(
            "/api/deliveries/ORDER-EDIT-UPDATED",
            json={**update, "actual_delivery_date": None, "status": "delivered"},
        )
        old_id = client.get("/api/deliveries/ORDER-EDIT-100")
        new_id = client.get("/api/deliveries/ORDER-EDIT-UPDATED")
        note_search = client.get("/api/deliveries", params={"search": "updated order notes"})
        duplicate_id = client.put("/api/deliveries/ORDER-EDIT-UPDATED", json=competing)
        unchanged = client.get("/api/deliveries/ORDER-EDIT-UPDATED")

    assert unauthenticated.status_code == 401
    assert missing_csrf.status_code == 403
    assert created.status_code == other_order.status_code == 201
    assert viewed.json()["product_name"] == "Desk lamp"
    assert updated.status_code == 200
    assert updated.json()["tracking_number"] == "ORDER-EDIT-UPDATED"
    assert updated.json()["product_name"] == "Updated desk lamp"
    assert updated.json()["shopping_platform"] == "Etsy"
    assert updated.json()["product_category"] == "Lighting"
    assert updated.json()["order_date"] == update["order_date"]
    assert updated.json()["expected_delivery_date"] == update["eta"]
    assert updated.json()["actual_delivery_date"] == update["actual_delivery_date"]
    assert updated.json()["order_notes"] == update["order_notes"]
    assert updated.json()["status"] == "delivered"
    assert cleared_actual_date.json()["actual_delivery_date"] == update["actual_delivery_date"]
    assert old_id.status_code == 404
    assert new_id.json() == updated.json()
    assert [order["tracking_number"] for order in note_search.json()] == [
        "ORDER-EDIT-UPDATED"
    ]
    assert duplicate_id.status_code == 409
    assert unchanged.json()["product_name"] == "Updated desk lamp"


def test_search_filter_validation_and_csv_export(tmp_path):
    with make_client(tmp_path) as client:
        login_test_user(client)
        client.post(
            "/api/deliveries",
            json={
                "tracking_number": "TEST-LATE",
                "product_name": "Late item",
                "shopping_platform": "Test shop",
                "recipient": "Test Recipient",
                "destination": "Test City",
                "carrier": "Test Carrier",
                "order_date": (date.today() - timedelta(days=4)).isoformat(),
                "eta": (date.today() - timedelta(days=2)).isoformat(),
                "status": "shipped",
            },
        )
        client.post(
            "/api/deliveries",
            json={
                "tracking_number": "TEST-MAYA",
                "product_name": "Maya's headphones",
                "shopping_platform": "Test shop",
                "recipient": "Maya Patel",
                "destination": "Test City",
                "carrier": "Test Carrier",
                "order_date": date.today().isoformat(),
                "eta": date.today().isoformat(),
                "actual_delivery_date": date.today().isoformat(),
                "status": "delivered",
            },
        )
        late = client.get("/api/deliveries", params={"status": "delayed"})
        search = client.get("/api/deliveries", params={"search": "maya"})
        invalid = client.post(
            "/api/deliveries",
            json={
                "tracking_number": "x" * 41,
                "recipient": " ",
                "destination": "Somewhere",
                "carrier": "Carrier",
                "eta": date.today().isoformat(),
                "status": "shipped",
            },
        )
        report = client.get(
            "/api/reports/deliveries.csv",
            params={"status": "delivered"},
        )

    assert late.status_code == 200
    assert all(item["status"] == "delayed" for item in late.json())
    assert len(search.json()) == 1
    assert search.json()[0]["recipient"] == "Maya Patel"
    assert invalid.status_code == 422
    assert report.status_code == 200
    assert "text/csv" in report.headers["content-type"]
    assert "Tracking number" in report.text
    assert "Order date" in report.text
    assert "Actual delivery date" in report.text
    assert "Maya Patel" in report.text


def test_delay_analytics_complaint_and_pdf_reports_use_recorded_dates(tmp_path: Path) -> None:
    today = date.today()
    common = {
        "recipient": "Report Test User",
        "destination": "Test City",
        "carrier": "Test Carrier",
        "order_date": (today - timedelta(days=10)).isoformat(),
    }
    orders = [
        {
            **common,
            "tracking_number": "LATE-OLD",
            "product_name": "Earlier delayed order",
            "shopping_platform": "Shop A",
            "eta": (today - timedelta(days=5)).isoformat(),
            "actual_delivery_date": (today - timedelta(days=2)).isoformat(),
            "status": "delivered",
        },
        {
            **common,
            "tracking_number": "LATE-NEW",
            "product_name": "Recent delayed order",
            "shopping_platform": "Shop A",
            "eta": (today - timedelta(days=3)).isoformat(),
            "actual_delivery_date": (today - timedelta(days=1)).isoformat(),
            "status": "delivered",
        },
        {
            **common,
            "tracking_number": "ON-TIME",
            "product_name": "On-time order",
            "shopping_platform": "Shop B",
            "eta": (today - timedelta(days=1)).isoformat(),
            "actual_delivery_date": (today - timedelta(days=1)).isoformat(),
            "status": "delivered",
        },
        {
            **common,
            "tracking_number": "OVERDUE",
            "product_name": "Overdue order",
            "shopping_platform": "Shop A",
            "eta": (today - timedelta(days=1)).isoformat(),
            "status": "pending",
        },
    ]

    with make_client(tmp_path) as client:
        login_test_user(client)
        created = [client.post("/api/deliveries", json=order) for order in orders]
        analytics = client.get("/api/analytics")
        dashboard = client.get("/api/dashboard")
        notifications = client.get("/api/notifications")
        overdue = client.get("/api/deliveries/OVERDUE")
        date_filter = client.get(
            "/api/deliveries",
            params={
                "platform": "Shop A",
                "date_from": (today - timedelta(days=11)).isoformat(),
                "date_to": today.isoformat(),
                "delayed_only": "true",
            },
        )
        complaint = client.get("/api/complaints/LATE-NEW")
        full_pdf = client.get("/api/reports/deliveries.pdf")
        order_pdf = client.get("/api/reports/deliveries/LATE-NEW.pdf")
        complaint_pdf = client.get("/api/reports/complaints/LATE-NEW.pdf")

    assert all(response.status_code == 201 for response in created)
    assert created[0].json()["delay_days"] == 3
    assert created[1].json()["delay_days"] == 2
    assert overdue.json()["status"] == "delayed"
    assert overdue.json()["delay_days"] == 1
    assert [item["tracking_number"] for item in date_filter.json()] == [
        "OVERDUE", "LATE-NEW", "LATE-OLD"
    ]
    result = analytics.json()
    assert result["metrics"] == {
        "average_delay_days": 2.0,
        "total_delayed_days": 6,
        "on_time_percentage": 33.3,
        "most_delayed_platform": "Shop A",
        "delayed_orders": 3,
        "on_time_orders": 1,
        "delivered_orders": 3,
        "total_orders": 4,
    }
    assert result["platforms"][0] == {
        "platform": "Shop A",
        "total_orders": 3,
        "delayed_orders": 3,
        "on_time_orders": 0,
        "average_delay_days": 2.0,
        "on_time_percentage": 0,
    }
    assert dashboard.json()["counts"]["delayed"] == 3
    assert dashboard.json()["counts"]["on_time"] == 1
    assert {item["kind"] for item in notifications.json()} == {"delayed"}
    assert "LATE-OLD" in complaint.json()["summary"]
    assert len(complaint.json()["previous_delayed_orders"]) == 2
    for report in (full_pdf, order_pdf, complaint_pdf):
        assert report.status_code == 200
        assert report.headers["content-type"] == "application/pdf"
        assert report.content.startswith(b"%PDF")


def test_order_data_and_reports_are_isolated_between_users(tmp_path: Path) -> None:
    first_client = make_client(tmp_path)
    second_client = make_client(tmp_path)
    second_user = {
        **TEST_USER,
        "name": "Second Account",
        "email": "second-account@example.com",
    }
    payload = {
        "tracking_number": "PRIVATE-ORDER",
        "product_name": "Private product",
        "shopping_platform": "Private shop",
        "recipient": "First User",
        "destination": "Private address",
        "carrier": "Private carrier",
        "eta": (date.today() - timedelta(days=1)).isoformat(),
        "status": "shipped",
    }
    with first_client, second_client:
        login_test_user(first_client)
        assert first_client.post("/api/deliveries", json=payload).status_code == 201
        second_client.post("/api/auth/register", json=second_user)
        login = second_client.post(
            "/api/auth/login",
            json={"email": second_user["email"], "password": second_user["password"]},
        )
        assert login.status_code == 200
        second_client.headers["X-CSRF-Token"] = second_client.cookies["sdt_csrf"]

        assert second_client.get("/api/deliveries").json() == []
        assert second_client.get("/api/dashboard").json()["counts"]["total"] == 0
        assert second_client.get("/api/analytics").json()["metrics"]["total_orders"] == 0
        assert second_client.get("/api/notifications").json() == []
        assert second_client.get("/api/deliveries/PRIVATE-ORDER").status_code == 404
        assert second_client.put(
            "/api/deliveries/PRIVATE-ORDER",
            json={**payload, "product_name": "Changed"},
        ).status_code == 404
        assert second_client.delete("/api/deliveries/PRIVATE-ORDER").status_code == 404
        assert second_client.get("/api/reports/deliveries.csv").text.find("PRIVATE-ORDER") == -1
        assert second_client.get("/api/reports/deliveries.pdf").status_code == 200
        assert second_client.get("/api/reports/deliveries/PRIVATE-ORDER.pdf").status_code == 404
        assert second_client.get("/api/complaints/PRIVATE-ORDER").status_code == 404


def test_all_supported_statuses_can_be_created_filtered_and_counted(tmp_path: Path) -> None:
    statuses = ("pending", "shipped", "delivered", "delayed", "cancelled")
    with make_client(tmp_path) as client:
        login_test_user(client)
        created = {}
        for index, status in enumerate(statuses):
            tracking_number = f"STATUS-{index}"
            response = client.post(
                "/api/deliveries",
                json={
                    "tracking_number": tracking_number,
                    "recipient": f"Status Recipient {status}",
                    "destination": "Test City",
                    "carrier": "Test Carrier",
                    "eta": (date.today() + timedelta(days=3)).isoformat(),
                    "status": status,
                },
            )
            created[status] = (tracking_number, response)
        filtered = {
            status: client.get("/api/deliveries", params={"status": status})
            for status in statuses
        }
        invalid_legacy_status = client.post(
            "/api/deliveries",
            json={
                "tracking_number": "STATUS-LEGACY",
                "recipient": "Legacy Status Recipient",
                "destination": "Test City",
                "carrier": "Test Carrier",
                "eta": (date.today() + timedelta(days=3)).isoformat(),
                "status": "in_transit",
            },
        )
        dashboard = client.get("/api/dashboard")

    for status, (tracking_number, response) in created.items():
        assert response.status_code == 201
        assert response.json()["status"] == status
        assert any(
            order["tracking_number"] == tracking_number
            for order in filtered[status].json()
        )
    assert invalid_legacy_status.status_code == 422
    counts = dashboard.json()["counts"]
    assert counts["pending"] == 1
    assert counts["shipped"] == 1
    assert counts["delivered"] == 1
    assert counts["delayed"] == 1
    assert counts["cancelled"] == 1
    assert counts["total"] == 5


def test_existing_database_is_migrated_for_product_details(tmp_path: Path) -> None:
    database_path = tmp_path / "test-deliveries.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE deliveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tracking_number TEXT NOT NULL COLLATE NOCASE UNIQUE,
                recipient TEXT NOT NULL,
                destination TEXT NOT NULL,
                carrier TEXT NOT NULL,
                eta TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('delayed', 'in_transit', 'delivered')),
                created_at TEXT NOT NULL,
                delivered_at TEXT
            )
            """
        )
        connection.execute(
            """
            INSERT INTO deliveries (
                tracking_number, recipient, destination, carrier, eta, status, created_at, delivered_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                "LEGACY-1",
                "Legacy Recipient",
                "Test City",
                "Test Carrier",
                (date.today() + timedelta(days=1)).isoformat(),
                "in_transit",
                date.today().isoformat(),
            ),
        )

    with make_client(tmp_path) as client:
        login_test_user(client)
        legacy_delivery = client.get("/api/deliveries/LEGACY-1")
        new_status_after_migration = client.post(
            "/api/deliveries",
            json={
                "tracking_number": "LEGACY-MIGRATION-NEW",
                "recipient": "New Status Recipient",
                "destination": "Test City",
                "carrier": "Test Carrier",
                "eta": (date.today() + timedelta(days=1)).isoformat(),
                "status": "cancelled",
            },
        )

    assert legacy_delivery.status_code == 404
    assert new_status_after_migration.status_code == 201
    assert new_status_after_migration.json()["status"] == "cancelled"
    with sqlite3.connect(database_path) as connection:
        legacy = connection.execute(
            "SELECT status, user_id, product_name, shopping_platform, product_category, order_date "
            "FROM deliveries WHERE tracking_number = ?",
            ("LEGACY-1",),
        ).fetchone()
    assert legacy == (
        "shipped",
        None,
        None,
        None,
        None,
        date.today().isoformat(),
    )


def test_generated_tracking_number_and_delete(tmp_path: Path) -> None:
    payload = {
        "recipient": "Generated ID Recipient",
        "destination": "Test City",
        "carrier": "Test Carrier",
        "eta": (date.today() + timedelta(days=1)).isoformat(),
        "order_date": (date.today() - timedelta(days=2)).isoformat(),
        "actual_delivery_date": date.today().isoformat(),
        "order_notes": "Call on arrival.",
    }
    with make_client(tmp_path) as client:
        login_test_user(client)
        created = client.post("/api/deliveries", json=payload)
        tracking_number = created.json()["tracking_number"]
        deleted = client.delete(f"/api/deliveries/{tracking_number}")
        missing = client.get(f"/api/deliveries/{tracking_number}")

    assert created.status_code == 201
    assert tracking_number.startswith("ST-")
    assert created.json()["status"] == "delivered"
    assert created.json()["order_date"] == payload["order_date"]
    assert created.json()["actual_delivery_date"] == payload["actual_delivery_date"]
    assert created.json()["order_notes"] == payload["order_notes"]
    assert deleted.status_code == 204
    assert missing.status_code == 404


def test_user_registration_validates_and_stores_only_a_password_hash(tmp_path: Path) -> None:
    payload = {
        "name": "  Riley Morgan  ",
        "email": "RILEY@example.com",
        "password": "DeliveryPass123!",
        "password_confirmation": "DeliveryPass123!",
    }
    mismatch_payload = {
        **payload,
        "email": "other@example.com",
        "password_confirmation": "DifferentPass123!",
    }
    weak_password_payload = {
        **payload,
        "email": "weak@example.com",
        "password": "short",
        "password_confirmation": "short",
    }
    with make_client(tmp_path) as client:
        created = client.post("/api/auth/register", json=payload)
        duplicate = client.post(
            "/api/auth/register",
            json={**payload, "email": "riley@EXAMPLE.com"},
        )
        mismatch = client.post("/api/auth/register", json=mismatch_payload)
        weak_password = client.post("/api/auth/register", json=weak_password_payload)

    with sqlite3.connect(tmp_path / "test-deliveries.db") as connection:
        stored_name, stored_email, password_hash = connection.execute(
            "SELECT name, email, password_hash FROM users"
        ).fetchone()

    assert created.status_code == 201
    assert set(created.json()) == {"id", "name", "email", "created_at"}
    assert created.json()["name"] == "Riley Morgan"
    assert created.json()["email"] == "riley@example.com"
    assert payload["password"] not in created.text
    assert duplicate.status_code == 409
    assert mismatch.status_code == 422
    assert weak_password.status_code == 422
    assert "DeliveryPass123!" not in mismatch.text
    assert "DifferentPass123!" not in mismatch.text
    assert (stored_name, stored_email) == ("Riley Morgan", "riley@example.com")
    assert password_hash.startswith("scrypt$16384$8$1$")
    assert password_hash != payload["password"]


def test_login_requires_csrf_for_mutations_and_logout_revokes_session(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        unauthenticated = client.get("/api/dashboard")
        register = client.post("/api/auth/register", json=TEST_USER)
        bad_login = client.post(
            "/api/auth/login",
            json={"email": TEST_USER["email"], "password": "WrongPassword123!"},
        )
        login = client.post(
            "/api/auth/login",
            json={"email": TEST_USER["email"].upper(), "password": TEST_USER["password"]},
        )
        cookie_headers = login.headers.get_list("set-cookie")
        session = client.get("/api/auth/session")
        missing_csrf = client.post(
            "/api/deliveries",
            json={
                "recipient": "No CSRF",
                "destination": "Test City",
                "carrier": "Test Carrier",
                "eta": date.today().isoformat(),
            },
        )
        csrf_token = client.cookies["sdt_csrf"]
        session_token = client.cookies["sdt_session"]
        with sqlite3.connect(tmp_path / "test-deliveries.db") as connection:
            stored_session, stored_csrf = connection.execute(
                "SELECT token_hash, csrf_token_hash FROM sessions"
            ).fetchone()
        client.headers["X-CSRF-Token"] = csrf_token
        logout = client.post("/api/auth/logout")
        revoked = client.get("/api/auth/session")
        after_logout = client.get("/api/dashboard")

    assert unauthenticated.status_code == 401
    assert register.status_code == 201
    assert bad_login.status_code == 401
    assert bad_login.json()["detail"] == "Email or password is incorrect."
    assert login.status_code == 200
    assert login.json()["user"]["email"] == TEST_USER["email"]
    assert any("sdt_session=" in header and "httponly" in header.lower() for header in cookie_headers)
    assert any("sdt_csrf=" in header and "samesite=strict" in header.lower() for header in cookie_headers)
    assert session.json()["user"]["email"] == TEST_USER["email"]
    assert "csrf_token_hash" not in session.text
    assert session.headers["cache-control"] == "no-store"
    assert session_token not in stored_session
    assert csrf_token not in stored_csrf
    assert missing_csrf.status_code == 403
    assert logout.status_code == 204
    assert revoked.status_code == 401
    assert after_logout.status_code == 401


def test_profile_can_be_viewed_and_updated_with_validation(tmp_path: Path) -> None:
    second_user = {
        **TEST_USER,
        "name": "Another User",
        "email": "another-user@example.com",
    }
    with make_client(tmp_path) as client:
        unauthenticated = client.get("/api/auth/profile")
        client.post("/api/auth/register", json=TEST_USER)
        client.post(
            "/api/auth/login",
            json={"email": TEST_USER["email"], "password": TEST_USER["password"]},
        )
        missing_csrf = client.patch(
            "/api/auth/profile",
            json={"name": "Riley Morgan", "email": "riley@example.com"},
        )
        csrf_token = client.cookies["sdt_csrf"]
        client.headers["X-CSRF-Token"] = csrf_token
        original = client.get("/api/auth/profile")
        updated = client.patch(
            "/api/auth/profile",
            json={"name": "  Riley Morgan  ", "email": "RILEY@EXAMPLE.COM"},
        )
        client.post("/api/auth/register", json=second_user)
        duplicate_email = client.patch(
            "/api/auth/profile",
            json={"name": "Changed Name", "email": second_user["email"]},
        )
        blank_name = client.patch(
            "/api/auth/profile",
            json={"name": "   ", "email": "riley@example.com"},
        )
        persisted = client.get("/api/auth/session")

    assert unauthenticated.status_code == 401
    assert missing_csrf.status_code == 403
    assert original.json() == {
        "id": updated.json()["id"],
        "name": TEST_USER["name"],
        "email": TEST_USER["email"],
    }
    assert updated.status_code == 200
    assert updated.json()["name"] == "Riley Morgan"
    assert updated.json()["email"] == "riley@example.com"
    assert duplicate_email.status_code == 409
    assert blank_name.status_code == 422
    assert persisted.json()["user"]["name"] == "Riley Morgan"
    assert persisted.json()["user"]["email"] == "riley@example.com"


def test_repeated_failed_login_attempts_are_rate_limited(tmp_path: Path) -> None:
    with make_client(tmp_path) as client:
        client.post("/api/auth/register", json=TEST_USER)
        failures = [
            client.post(
                "/api/auth/login",
                json={"email": TEST_USER["email"], "password": "WrongPassword123!"},
            )
            for _ in range(10)
        ]
        limited = client.post(
            "/api/auth/login",
            json={"email": TEST_USER["email"], "password": TEST_USER["password"]},
        )

    assert all(response.status_code == 401 for response in failures)
    assert limited.status_code == 429
