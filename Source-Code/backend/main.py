from __future__ import annotations

import csv
import hashlib
import io
import secrets
import sqlite3
import html
import os
from collections.abc import Awaitable, Callable, Generator
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
import unicodedata

from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .schemas import (
    DeliveryCreate,
    DeliveryStatusUpdate,
    DeliveryUpdate,
    UserLogin,
    UserProfileUpdate,
    UserRegistration,
    UserRegistrationResponse,
)


APP_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATABASE_PATH = Path(
    os.environ.get(
        "SMART_DELIVERY_DATABASE",
        str(Path(__file__).resolve().parent / "deliveries.db"),
    )
).expanduser()
DeliveryFilter = Literal["pending", "shipped", "delivered", "delayed", "cancelled"]
SESSION_COOKIE = "sdt_session"
CSRF_COOKIE = "sdt_csrf"
SESSION_LIFETIME = timedelta(hours=12)
LOGIN_WINDOW = timedelta(minutes=15)
MAX_LOGIN_ATTEMPTS = 10


def connect(database_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def database(database_path: Path) -> Generator[sqlite3.Connection, None, None]:
    connection = connect(database_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(database_path: Path) -> None:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    with database(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS deliveries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tracking_number TEXT NOT NULL COLLATE NOCASE UNIQUE,
                recipient TEXT NOT NULL,
                destination TEXT NOT NULL,
                carrier TEXT NOT NULL,
                eta TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('pending', 'shipped', 'delivered', 'delayed', 'cancelled')
                ),
                created_at TEXT NOT NULL,
                delivered_at TEXT,
                product_name TEXT,
                shopping_platform TEXT,
                product_category TEXT,
                order_date TEXT,
                order_notes TEXT
            )
            """
        )
        delivery_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(deliveries)")
        }
        for column in (
            "product_name",
            "shopping_platform",
            "product_category",
            "order_date",
            "order_notes",
        ):
            if column not in delivery_columns:
                connection.execute(f"ALTER TABLE deliveries ADD COLUMN {column} TEXT")
        delivery_schema = connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'deliveries'"
        ).fetchone()
        has_legacy_status_constraint = (
            delivery_schema is not None
            and "'in_transit'" in delivery_schema["sql"]
        )
        has_legacy_status_values = connection.execute(
            "SELECT 1 FROM deliveries WHERE status = 'in_transit' LIMIT 1"
        ).fetchone() is not None
        if has_legacy_status_constraint or has_legacy_status_values:
            connection.execute(
                """
                CREATE TABLE deliveries_status_migration (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tracking_number TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    recipient TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    carrier TEXT NOT NULL,
                    eta TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (
                        status IN ('pending', 'shipped', 'delivered', 'delayed', 'cancelled')
                    ),
                    created_at TEXT NOT NULL,
                    delivered_at TEXT,
                    product_name TEXT,
                    shopping_platform TEXT,
                    product_category TEXT,
                    order_date TEXT,
                    order_notes TEXT
                )
                """
            )
            connection.execute(
                """
                INSERT INTO deliveries_status_migration (
                    id, tracking_number, recipient, destination, carrier, eta, status,
                    created_at, delivered_at, product_name, shopping_platform,
                    product_category, order_date, order_notes
                )
                SELECT
                    id, tracking_number, recipient, destination, carrier, eta,
                    CASE status WHEN 'in_transit' THEN 'shipped' ELSE status END,
                    created_at, delivered_at, product_name, shopping_platform,
                    product_category, order_date, order_notes
                FROM deliveries
                """
            )
            connection.execute("DROP TABLE deliveries")
            connection.execute(
                "ALTER TABLE deliveries_status_migration RENAME TO deliveries"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_deliveries_status_eta ON deliveries(status, eta)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_deliveries_created_at ON deliveries(created_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS app_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf_token_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        delivery_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(deliveries)")
        }
        if "user_id" not in delivery_columns:
            connection.execute(
                "ALTER TABLE deliveries ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_deliveries_user_eta ON deliveries(user_id, eta)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS login_attempts (
                address_hash TEXT PRIMARY KEY,
                attempts INTEGER NOT NULL,
                window_started_at TEXT NOT NULL
            )
            """
        )
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (utc_now(),))
        connection.execute(
            "UPDATE deliveries SET order_date = created_at WHERE order_date IS NULL"
        )


def delivery_status(row: sqlite3.Row, today: str) -> str:
    if row["status"] in {"pending", "shipped"} and row["eta"] < today:
        return "delayed"
    return row["status"]


def delivery_delay_days(row: sqlite3.Row, today: str) -> int:
    if row["status"] == "delivered" and row["delivered_at"]:
        actual_date = date.fromisoformat(row["delivered_at"])
    elif row["status"] in {"pending", "shipped", "delayed"}:
        actual_date = date.fromisoformat(today)
    else:
        return 0
    expected_date = date.fromisoformat(row["eta"])
    return max(0, (actual_date - expected_date).days)


def serialize_delivery(row: sqlite3.Row, today: str) -> dict[str, object]:
    delay_days = delivery_delay_days(row, today)
    return {
        "tracking_number": row["tracking_number"],
        "recipient": row["recipient"],
        "destination": row["destination"],
        "carrier": row["carrier"],
        "product_name": row["product_name"],
        "shopping_platform": row["shopping_platform"],
        "product_category": row["product_category"],
        "order_date": row["order_date"],
        "expected_delivery_date": row["eta"],
        "actual_delivery_date": row["delivered_at"],
        "order_notes": row["order_notes"],
        "eta": row["eta"],
        "status": delivery_status(row, today),
        "delay_days": delay_days,
        "delivery_timing": "delayed" if delay_days > 0 else (
            "on_time" if row["status"] == "delivered" else "pending"
        ),
        "created_at": row["created_at"],
        "delivered_at": row["delivered_at"],
    }


def get_deliveries(
    connection: sqlite3.Connection,
    today: str,
    user_id: int,
    search: str | None = None,
    status_filter: DeliveryFilter | None = None,
    platform: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    delayed_only: bool = False,
) -> list[dict[str, object]]:
    conditions: list[str] = ["user_id = ?"]
    parameters: list[object] = [user_id]

    if status_filter == "delayed":
        conditions.append(
            "(status = 'delayed' OR (status IN ('pending', 'shipped') AND eta < ?) "
            "OR (status = 'delivered' AND delivered_at > eta))"
        )
        parameters.append(today)
    elif status_filter == "shipped":
        conditions.append("status = 'shipped' AND eta >= ?")
        parameters.append(today)
    elif status_filter == "pending":
        conditions.append("status = 'pending'")
    elif status_filter == "delivered":
        conditions.append("status = 'delivered'")
    elif status_filter == "cancelled":
        conditions.append("status = 'cancelled'")

    if platform:
        conditions.append("shopping_platform = ? COLLATE NOCASE")
        parameters.append(platform.strip())
    if date_from:
        conditions.append("order_date >= ?")
        parameters.append(date_from.isoformat())
    if date_to:
        conditions.append("order_date <= ?")
        parameters.append(date_to.isoformat())
    if delayed_only and status_filter != "delayed":
        conditions.append(
            "(status = 'delayed' OR (status IN ('pending', 'shipped') AND eta < ?) "
            "OR (status = 'delivered' AND delivered_at > eta))"
        )
        parameters.append(today)

    if search:
        escaped_search = search.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        search_pattern = f"%{escaped_search}%"
        conditions.append(
            """
            (tracking_number LIKE ? ESCAPE '\\'
             OR recipient LIKE ? ESCAPE '\\'
             OR destination LIKE ? ESCAPE '\\'
             OR carrier LIKE ? ESCAPE '\\'
             OR product_name LIKE ? ESCAPE '\\'
             OR shopping_platform LIKE ? ESCAPE '\\'
             OR product_category LIKE ? ESCAPE '\\'
             OR order_date LIKE ? ESCAPE '\\'
             OR eta LIKE ? ESCAPE '\\'
             OR delivered_at LIKE ? ESCAPE '\\'
             OR order_notes LIKE ? ESCAPE '\\')
            """
        )
        parameters.extend([search_pattern] * 11)

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = connection.execute(
        f"SELECT * FROM deliveries {where_clause} ORDER BY created_at DESC, id DESC",
        parameters,
    ).fetchall()
    return [serialize_delivery(row, today) for row in rows]


def analytics_summary(
    connection: sqlite3.Connection,
    user_id: int,
    today: date,
) -> dict[str, object]:
    deliveries = get_deliveries(connection, today.isoformat(), user_id)
    status_counts = {
        status_name: sum(item["status"] == status_name for item in deliveries)
        for status_name in ("pending", "shipped", "delivered", "delayed", "cancelled")
    }
    platform_data: dict[str, dict[str, int | float]] = {}
    late_days: list[int] = []
    delayed_order_count = 0
    delivered_on_time = 0
    delivered_total = 0
    monthly: dict[str, dict[str, int]] = {}

    for delivery in deliveries:
        platform_name = delivery["shopping_platform"] or "Unspecified"
        platform = platform_data.setdefault(
            platform_name,
            {
                "total_orders": 0,
                "delayed_orders": 0,
                "on_time_orders": 0,
                "delivered_orders": 0,
                "delay_days": 0,
            },
        )
        platform["total_orders"] += 1
        days = int(delivery["delay_days"] or 0)
        if days or delivery["status"] == "delayed":
            platform["delayed_orders"] += 1
            delayed_order_count += 1
        if days:
            platform["delay_days"] += days
            late_days.append(days)
        if delivery["status"] == "delivered" and delivery["actual_delivery_date"]:
            platform["delivered_orders"] += 1
            delivered_total += 1
            if days == 0:
                delivered_on_time += 1
                platform["on_time_orders"] += 1
            delivery_month = delivery["actual_delivery_date"][:7]
            month_data = monthly.setdefault(delivery_month, {"on_time": 0, "delayed": 0})
            month_data["delayed" if days else "on_time"] += 1

    platform_summary = []
    for name, values in platform_data.items():
        platform_delivered = int(values["delivered_orders"])
        platform_summary.append(
            {
                "platform": name,
                "total_orders": values["total_orders"],
                "delayed_orders": values["delayed_orders"],
                "on_time_orders": values["on_time_orders"],
                "average_delay_days": round(
                    int(values["delay_days"]) / int(values["delayed_orders"]), 1
                ) if values["delayed_orders"] else 0,
                "on_time_percentage": round(
                    int(values["on_time_orders"]) / platform_delivered * 100, 1
                ) if platform_delivered else 0,
            }
        )
    platform_summary.sort(
        key=lambda item: (-int(item["delayed_orders"]), str(item["platform"]).casefold())
    )

    recent_months = []
    first_month = date(today.year, today.month, 1)
    for offset in range(11, -1, -1):
        month_number = first_month.month - offset
        year = first_month.year
        while month_number <= 0:
            year -= 1
            month_number += 12
        month = f"{year:04d}-{month_number:02d}"
        values = monthly.get(month, {"on_time": 0, "delayed": 0})
        recent_months.append({"month": month, **values})

    most_delayed = platform_summary[0] if platform_summary and platform_summary[0]["delayed_orders"] else None
    return {
        "status_distribution": status_counts,
        "platforms": platform_summary,
        "performance_trend": recent_months,
        "metrics": {
            "average_delay_days": round(sum(late_days) / len(late_days), 1) if late_days else 0,
            "total_delayed_days": sum(late_days),
            "on_time_percentage": round(delivered_on_time / delivered_total * 100, 1) if delivered_total else 0,
            "most_delayed_platform": most_delayed["platform"] if most_delayed else None,
            "delayed_orders": delayed_order_count,
            "on_time_orders": delivered_on_time,
            "delivered_orders": delivered_total,
            "total_orders": len(deliveries),
        },
    }


def dashboard_summary(
    connection: sqlite3.Connection,
    user_id: int,
    today: date,
) -> dict[str, object]:
    today_text = today.isoformat()
    rows = connection.execute(
        "SELECT * FROM deliveries WHERE user_id = ? ORDER BY created_at DESC, id DESC",
        (user_id,),
    ).fetchall()
    deliveries = [serialize_delivery(row, today_text) for row in rows]
    late = [
        item for item in deliveries
        if int(item["delay_days"] or 0) > 0 or item["status"] == "delayed"
    ]
    shipped = [item for item in deliveries if item["status"] == "shipped"]
    pending = [item for item in deliveries if item["status"] == "pending"]
    delivered = [item for item in deliveries if item["status"] == "delivered"]
    cancelled = [item for item in deliveries if item["status"] == "cancelled"]
    week_start = today - timedelta(days=6)
    completed = connection.execute(
        """
        SELECT eta, delivered_at
        FROM deliveries
        WHERE user_id = ? AND status = 'delivered' AND delivered_at BETWEEN ? AND ?
        """,
        (user_id, week_start.isoformat(), today_text),
    ).fetchall()
    performance_by_date: dict[str, dict[str, int]] = {}
    for item in completed:
        day_counts = performance_by_date.setdefault(
            item["delivered_at"], {"on_time": 0, "late": 0}
        )
        key = "on_time" if item["delivered_at"] <= item["eta"] else "late"
        day_counts[key] += 1

    performance = []
    for offset in range(7):
        day = week_start + timedelta(days=offset)
        counts = performance_by_date.get(day.isoformat(), {"on_time": 0, "late": 0})
        performance.append(
            {
                "date": day.isoformat(),
                "label": day.strftime("%a").upper(),
                "on_time": counts["on_time"],
                "late": counts["late"],
            }
        )

    late.sort(key=lambda item: str(item["eta"]))
    upcoming = [
        item for item in deliveries
        if item["status"] in {"pending", "shipped"}
        and today_text <= str(item["eta"]) <= (today + timedelta(days=3)).isoformat()
    ]
    return {
        "counts": {
            "delayed": len(late),
            "pending": len(pending),
            "shipped": len(shipped),
            "delivered": len(delivered),
            "cancelled": len(cancelled),
            "delivered_today": sum(
                item["status"] == "delivered" and item["delivered_at"] == today_text
                for item in deliveries
            ),
            "on_time": sum(
                item["status"] == "delivered" and int(item["delay_days"] or 0) == 0
                for item in deliveries
            ),
            "total": len(deliveries),
        },
        "attention": late[:3],
        "performance": performance,
        "upcoming": upcoming,
        "deliveries": deliveries,
    }


def generate_pdf_report(
    title: str,
    deliveries: list[dict[str, object]],
    notes: str | None = None,
) -> bytes:
    output = io.BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=(A4[1], A4[0]),
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=report_text(title),
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="ReportSubtitle",
        parent=styles["Normal"],
        textColor=colors.HexColor("#5f6f82"),
        fontSize=9,
        leading=13,
        spaceAfter=12,
    ))
    styles.add(ParagraphStyle(
        name="ReportCell",
        parent=styles["Normal"],
        fontSize=7.5,
        leading=10,
    ))
    story = [
        Paragraph(html.escape(report_text(title)), styles["Title"]),
        Paragraph(
            f"Generated {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M %Z')} - "
            f"Based only on {len(deliveries)} order record(s) in your account.",
            styles["ReportSubtitle"],
        ),
    ]
    if notes:
        note_html = html.escape(report_text(notes)).replace("\n", "<br/>")
        story.extend([Paragraph("Complaint summary", styles["Heading2"]), Paragraph(note_html, styles["ReportCell"]), Spacer(1, 8)])
    headings = [
        "Order ID", "Product", "Platform", "Order date", "Promised", "Actual",
        "Status", "Delay days",
    ]
    rows: list[list[object]] = [[Paragraph(value, styles["ReportCell"]) for value in headings]]
    for delivery in deliveries:
        rows.append([
            Paragraph(html.escape(report_text(str(delivery.get("tracking_number") or ""))), styles["ReportCell"]),
            Paragraph(html.escape(report_text(str(delivery.get("product_name") or "Not specified"))), styles["ReportCell"]),
            Paragraph(html.escape(report_text(str(delivery.get("shopping_platform") or "Not specified"))), styles["ReportCell"]),
            Paragraph(html.escape(report_text(str(delivery.get("order_date") or ""))), styles["ReportCell"]),
            Paragraph(html.escape(str(delivery.get("expected_delivery_date") or "")), styles["ReportCell"]),
            Paragraph(html.escape(str(delivery.get("actual_delivery_date") or "Not delivered")), styles["ReportCell"]),
            Paragraph(html.escape(report_text(str(delivery.get("status") or ""))), styles["ReportCell"]),
            Paragraph(str(delivery.get("delay_days") or 0), styles["ReportCell"]),
        ])
    table = Table(rows, colWidths=[28 * mm, 44 * mm, 35 * mm, 25 * mm, 26 * mm, 26 * mm, 25 * mm, 20 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#173b68")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#dce5ef")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f7fb")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(table)
    story.append(Spacer(1, 10))
    story.append(Paragraph(
        "Delay days are calculated by comparing the promised delivery date with the "
        "actual delivery date, or today's date for an overdue undelivered order.",
        styles["ReportSubtitle"],
    ))
    for delivery in deliveries:
        detail = (
            f"<b>{html.escape(report_text(str(delivery.get('tracking_number') or 'Order')))}</b> - "
            f"Category: {html.escape(report_text(str(delivery.get('product_category') or 'Not specified')))}; "
            f"Recipient: {html.escape(report_text(str(delivery.get('recipient') or 'Not specified')))}; "
            f"Destination: {html.escape(report_text(str(delivery.get('destination') or 'Not specified')))}; "
            f"Carrier: {html.escape(report_text(str(delivery.get('carrier') or 'Not specified')))}; "
            f"Notes: {html.escape(report_text(str(delivery.get('order_notes') or 'None')))}"
        )
        story.append(Paragraph(detail, styles["ReportCell"]))
        story.append(Spacer(1, 4))
    document.build(story)
    return output.getvalue()


def build_complaint_summary(
    order: dict[str, object],
    deliveries: list[dict[str, object]],
) -> dict[str, object]:
    platform = order.get("shopping_platform")
    previous_delays = [
        item for item in deliveries
        if item.get("tracking_number") != order.get("tracking_number")
        and item.get("shopping_platform") == platform
        and (
            int(item.get("delay_days") or 0) > 0
            or item.get("status") == "delayed"
        )
    ]
    previous_delays.sort(
        key=lambda item: str(item.get("actual_delivery_date") or item.get("eta") or ""),
        reverse=True,
    )
    delay_days = int(order.get("delay_days") or 0)
    order_id = str(order.get("tracking_number") or "")
    promised = str(order.get("expected_delivery_date") or "")
    actual = str(order.get("actual_delivery_date") or "Not delivered yet")
    platform_name = str(platform or "Unspecified platform")
    summary = (
        f"Subject: Delivery delay complaint for order {order_id}\n\n"
        f"I am contacting you about order {order_id} placed through {platform_name}. "
        f"The promised delivery date was {promised}; the actual delivery date was {actual}. "
        f"This order was delayed by {delay_days} day(s) based on the dates recorded in my "
        f"personal delivery history.\n\n"
    )
    if previous_delays:
        summary += f"My records also show {len(previous_delays)} previous delayed order(s) on {platform_name}:\n"
        summary += "\n".join(
            f"- {item.get('tracking_number')}: promised {item.get('expected_delivery_date')}, "
            f"delivered {item.get('actual_delivery_date') or 'not yet delivered'} "
            f"({item.get('delay_days')} day(s) late)"
            for item in previous_delays
        )
    else:
        summary += f"My personal records show no previous delayed orders for {platform_name}."
    summary += (
        "\n\nPlease review the delivery timeline and advise what resolution is available. "
        "I have attached my order record as supporting documentation."
    )
    return {"summary": summary, "previous_delayed_orders": previous_delays}


def create_app(database_path: Path = DEFAULT_DATABASE_PATH) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        initialize_database(database_path)
        yield

    app = FastAPI(
        title="Smart Delivery Tracker API",
        description="API for shipment records, delivery summaries, and reports.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.database_path = database_path

    @app.middleware("http")
    async def disable_api_caching(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        error: RequestValidationError,
    ) -> Response:
        if request.url.path in {"/api/auth/register", "/api/auth/login"}:
            details = [
                {
                    "loc": issue.get("loc"),
                    "msg": issue.get("msg"),
                    "type": issue.get("type"),
                }
                for issue in error.errors()
            ]
            return JSONResponse(status_code=422, content={"detail": details})
        return await request_validation_exception_handler(request, error)

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/auth/login", tags=["users"])
    def login(
        credentials: UserLogin,
        request: Request,
        response: Response,
    ) -> dict[str, dict[str, int | str]]:
        now = datetime.now(timezone.utc)
        client_address = request.client.host if request.client else "unknown"
        address_hash = digest_token(client_address)
        with database(request.app.state.database_path) as connection:
            attempt = connection.execute(
                "SELECT attempts, window_started_at FROM login_attempts WHERE address_hash = ?",
                (address_hash,),
            ).fetchone()
            if attempt and now < datetime.fromisoformat(attempt["window_started_at"]) + LOGIN_WINDOW:
                if attempt["attempts"] >= MAX_LOGIN_ATTEMPTS:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail="Too many sign-in attempts. Try again in 15 minutes.",
                    )
                connection.execute(
                    "UPDATE login_attempts SET attempts = attempts + 1 WHERE address_hash = ?",
                    (address_hash,),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO login_attempts (address_hash, attempts, window_started_at)
                    VALUES (?, 1, ?)
                    ON CONFLICT(address_hash) DO UPDATE SET
                        attempts = 1,
                        window_started_at = excluded.window_started_at
                    """,
                    (address_hash, now.isoformat(timespec="seconds")),
                )

        with database(request.app.state.database_path) as connection:
            user = connection.execute(
                "SELECT id, name, email, password_hash FROM users WHERE email = ?",
                (credentials.email,),
            ).fetchone()
        password = credentials.password.get_secret_value()
        password_hash = user["password_hash"] if user is not None else DUMMY_PASSWORD_HASH
        if not verify_password(password, password_hash) or user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Email or password is incorrect.",
            )

        session_token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        expires_at = (now + SESSION_LIFETIME).isoformat(timespec="seconds")
        token_hash = digest_token(session_token)
        csrf_hash = digest_token(csrf_token)
        with database(request.app.state.database_path) as connection:
            connection.execute(
                "DELETE FROM sessions WHERE expires_at <= ?",
                (now.isoformat(timespec="seconds"),),
            )
            connection.execute(
                "DELETE FROM login_attempts WHERE address_hash = ?",
                (address_hash,),
            )
            previous_token = request.cookies.get(SESSION_COOKIE)
            if previous_token:
                connection.execute(
                    "DELETE FROM sessions WHERE token_hash = ?",
                    (digest_token(previous_token),),
                )
            connection.execute(
                """
                INSERT INTO sessions (token_hash, user_id, csrf_token_hash, expires_at, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    token_hash,
                    user["id"],
                    csrf_hash,
                    expires_at,
                    now.isoformat(timespec="seconds"),
                ),
            )
        set_auth_cookies(response, request, session_token, csrf_token)
        return {
            "user": {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
            }
        }

    @app.get("/api/auth/session", tags=["users"])
    def auth_session(
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, dict[str, int | str]]:
        return {"user": public_user(user)}

    @app.get("/api/auth/profile", tags=["users"])
    def get_profile(
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, int | str]:
        return public_user(user)

    @app.patch("/api/auth/profile", tags=["users"])
    def update_profile(
        profile: UserProfileUpdate,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, int | str]:
        verify_csrf(request, user)
        try:
            with database(request.app.state.database_path) as connection:
                connection.execute(
                    "UPDATE users SET name = ?, email = ? WHERE id = ?",
                    (profile.name, profile.email, user["id"]),
                )
                row = connection.execute(
                    "SELECT id, name, email FROM users WHERE id = ?",
                    (user["id"],),
                ).fetchone()
        except sqlite3.IntegrityError as error:
            if "users.email" in str(error).lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An account with that email already exists.",
                ) from error
            raise
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Account not found.",
            )
        return dict(row)

    @app.post("/api/auth/logout", tags=["users"])
    def logout(
        request: Request,
        response: Response,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> Response:
        verify_csrf(request, user)
        token = request.cookies.get(SESSION_COOKIE)
        if token is None:
            raise HTTPException(status_code=401, detail="Authentication required.")
        with database(request.app.state.database_path) as connection:
            connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (digest_token(token),)
            )
        clear_auth_cookies(response, request)
        response.status_code = status.HTTP_204_NO_CONTENT
        return response

    @app.post(
        "/api/auth/register",
        status_code=status.HTTP_201_CREATED,
        response_model=UserRegistrationResponse,
        tags=["users"],
    )
    def register_user(
        registration: UserRegistration,
        request: Request,
    ) -> dict[str, int | str]:
        password_hash = hash_password(registration.password.get_secret_value())
        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            with database(request.app.state.database_path) as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO users (name, email, password_hash, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        registration.name,
                        registration.email,
                        password_hash,
                        created_at,
                    ),
                )
                row = connection.execute(
                    "SELECT id, name, email, created_at FROM users WHERE id = ?",
                    (cursor.lastrowid,),
                ).fetchone()
        except sqlite3.IntegrityError as error:
            if "users.email" in str(error).lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An account with that email already exists.",
                ) from error
            raise
        if row is None:
            raise RuntimeError("The new account could not be read back from SQLite.")
        return dict(row)

    @app.get("/api/dashboard", tags=["dashboard"])
    def dashboard(
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, object]:
        today = date.today()
        with database(request.app.state.database_path) as connection:
            return dashboard_summary(connection, int(user["id"]), today)

    @app.get("/api/analytics", tags=["dashboard"])
    def analytics(
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, object]:
        with database(request.app.state.database_path) as connection:
            return analytics_summary(connection, int(user["id"]), date.today())

    @app.get("/api/notifications", tags=["dashboard"])
    def notifications(
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> list[dict[str, object]]:
        today = date.today()
        with database(request.app.state.database_path) as connection:
            deliveries = get_deliveries(
                connection, today.isoformat(), int(user["id"])
            )
        notices: list[dict[str, object]] = []
        for delivery in deliveries:
            days = int(delivery["delay_days"] or 0)
            if days or delivery["status"] == "delayed":
                notices.append({
                    "kind": "delayed",
                    "order_id": delivery["tracking_number"],
                    "platform": delivery["shopping_platform"],
                    "message": (
                        f"{delivery['tracking_number']} is {days} day(s) late."
                        if days else f"{delivery['tracking_number']} is flagged for delivery follow-up."
                    ),
                    "delay_days": days,
                })
            elif delivery["status"] in {"pending", "shipped"} and (
                today <= date.fromisoformat(str(delivery["eta"])) <= today + timedelta(days=3)
            ):
                notices.append({
                    "kind": "upcoming",
                    "order_id": delivery["tracking_number"],
                    "platform": delivery["shopping_platform"],
                    "message": f"{delivery['tracking_number']} is due on {delivery['eta']}.",
                    "delay_days": 0,
                })
        return notices

    @app.get("/api/deliveries", tags=["deliveries"])
    def list_deliveries(
        request: Request,
        search: str | None = Query(default=None, max_length=100),
        status_filter: DeliveryFilter | None = Query(default=None, alias="status"),
        platform: str | None = Query(default=None, max_length=80),
        date_from: date | None = Query(default=None),
        date_to: date | None = Query(default=None),
        delayed_only: bool = Query(default=False),
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> list[dict[str, object]]:
        if date_from and date_to and date_from > date_to:
            raise HTTPException(status_code=422, detail="Start date must be on or before end date.")
        today = date.today().isoformat()
        with database(request.app.state.database_path) as connection:
            return get_deliveries(
                connection,
                today,
                int(user["id"]),
                search,
                status_filter,
                platform,
                date_from,
                date_to,
                delayed_only,
            )

    @app.get("/api/deliveries/{tracking_number}", tags=["deliveries"])
    def get_delivery(
        tracking_number: str,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, object]:
        with database(request.app.state.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM deliveries WHERE tracking_number = ? AND user_id = ?",
                (tracking_number, user["id"]),
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Delivery not found.")
        return serialize_delivery(row, date.today().isoformat())

    @app.post(
        "/api/deliveries",
        status_code=status.HTTP_201_CREATED,
        tags=["deliveries"],
    )
    def create_delivery(
        delivery: DeliveryCreate,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, object]:
        verify_csrf(request, user)
        tracking_number = delivery.tracking_number or create_tracking_number()
        delivery_status_value = (
            "delivered" if delivery.actual_delivery_date else delivery.status
        )
        if delivery.actual_delivery_date:
            delivered_at = delivery.actual_delivery_date.isoformat()
        elif delivery_status_value == "delivered":
            delivered_at = date.today().isoformat()
        else:
            delivered_at = None
        order_date = (delivery.order_date or date.today()).isoformat()
        try:
            with database(request.app.state.database_path) as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO deliveries (
                        tracking_number, recipient, destination, carrier, eta, status, created_at, delivered_at,
                        product_name, shopping_platform, product_category, order_date, order_notes, user_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        tracking_number,
                        delivery.recipient,
                        delivery.destination,
                        delivery.carrier,
                        delivery.eta.isoformat(),
                        delivery_status_value,
                        date.today().isoformat(),
                        delivered_at,
                        delivery.product_name,
                        delivery.shopping_platform,
                        delivery.product_category,
                        order_date,
                        delivery.order_notes,
                        user["id"],
                    ),
                )
                row = connection.execute(
                    "SELECT * FROM deliveries WHERE id = ?", (cursor.lastrowid,)
                ).fetchone()
        except sqlite3.IntegrityError as error:
            if "tracking_number" in str(error).lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="That tracking number already exists.",
                ) from error
            raise
        if row is None:
            raise RuntimeError("The new delivery could not be read back from SQLite.")
        return serialize_delivery(row, date.today().isoformat())

    @app.put(
        "/api/deliveries/{tracking_number}",
        tags=["deliveries"],
    )
    def replace_delivery(
        tracking_number: str,
        delivery: DeliveryUpdate,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, object]:
        verify_csrf(request, user)
        updated_tracking_number = delivery.tracking_number or tracking_number
        delivery_status_value = (
            "delivered" if delivery.actual_delivery_date else delivery.status
        )
        if delivery.actual_delivery_date:
            delivered_at = delivery.actual_delivery_date.isoformat()
        else:
            delivered_at = None
        order_date = (delivery.order_date or date.today()).isoformat()
        try:
            with database(request.app.state.database_path) as connection:
                cursor = connection.execute(
                    """
                    UPDATE deliveries
                    SET tracking_number = ?,
                        recipient = ?,
                        destination = ?,
                        carrier = ?,
                        eta = ?,
                        status = ?,
                        delivered_at = CASE
                            WHEN ? = 'delivered' THEN COALESCE(?, delivered_at, ?)
                            ELSE NULL
                        END,
                        product_name = ?,
                        shopping_platform = ?,
                        product_category = ?,
                        order_date = ?,
                        order_notes = ?
                    WHERE tracking_number = ? AND user_id = ?
                    """,
                    (
                        updated_tracking_number,
                        delivery.recipient,
                        delivery.destination,
                        delivery.carrier,
                        delivery.eta.isoformat(),
                        delivery_status_value,
                        delivery_status_value,
                        delivered_at,
                        date.today().isoformat(),
                        delivery.product_name,
                        delivery.shopping_platform,
                        delivery.product_category,
                        order_date,
                        delivery.order_notes,
                        tracking_number,
                        user["id"],
                    ),
                )
                if cursor.rowcount == 0:
                    raise HTTPException(status_code=404, detail="Delivery not found.")
                row = connection.execute(
                    "SELECT * FROM deliveries WHERE tracking_number = ? AND user_id = ?",
                    (updated_tracking_number, user["id"]),
                ).fetchone()
        except sqlite3.IntegrityError as error:
            if "tracking_number" in str(error).lower():
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="That order ID already exists.",
                ) from error
            raise
        if row is None:
            raise RuntimeError("The updated order could not be read back from SQLite.")
        return serialize_delivery(row, date.today().isoformat())

    @app.patch(
        "/api/deliveries/{tracking_number}/status",
        tags=["deliveries"],
    )
    def update_delivery_status(
        tracking_number: str,
        update: DeliveryStatusUpdate,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, object]:
        verify_csrf(request, user)
        with database(request.app.state.database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE deliveries
                SET status = ?,
                    delivered_at = CASE
                        WHEN ? = 'delivered' THEN COALESCE(delivered_at, ?)
                        ELSE NULL
                    END
                WHERE tracking_number = ? AND user_id = ?
                """,
                (
                    update.status,
                    update.status,
                    date.today().isoformat(),
                    tracking_number,
                    user["id"],
                ),
            )
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Delivery not found.")
            row = connection.execute(
                "SELECT * FROM deliveries WHERE tracking_number = ? AND user_id = ?",
                (tracking_number, user["id"]),
            ).fetchone()
        if row is None:
            raise RuntimeError("The updated delivery could not be read back from SQLite.")
        return serialize_delivery(row, date.today().isoformat())

    @app.delete(
        "/api/deliveries/{tracking_number}",
        status_code=status.HTTP_204_NO_CONTENT,
        tags=["deliveries"],
    )
    def delete_delivery(
        tracking_number: str,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> Response:
        verify_csrf(request, user)
        with database(request.app.state.database_path) as connection:
            cursor = connection.execute(
                "DELETE FROM deliveries WHERE tracking_number = ? AND user_id = ?",
                (tracking_number, user["id"]),
            )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Delivery not found.")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/api/reports/deliveries.csv", tags=["reports"])
    def export_deliveries(
        request: Request,
        search: str | None = Query(default=None, max_length=100),
        status_filter: DeliveryFilter | None = Query(default=None, alias="status"),
        platform: str | None = Query(default=None, max_length=80),
        date_from: date | None = Query(default=None),
        date_to: date | None = Query(default=None),
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> Response:
        if date_from and date_to and date_from > date_to:
            raise HTTPException(status_code=422, detail="Start date must be on or before end date.")
        today = date.today().isoformat()
        with database(request.app.state.database_path) as connection:
            deliveries = get_deliveries(
                connection, today, int(user["id"]), search, status_filter,
                platform, date_from, date_to,
            )
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(
            [
                "Tracking number",
                "Product name",
                "Shopping platform",
                "Product category",
                "Order date",
                "Expected delivery date",
                "Actual delivery date",
                "Order notes",
                "Recipient",
                "Destination",
                "Carrier",
                "Estimated arrival",
                "Status",
                "Delay days",
            ]
        )
        for delivery in deliveries:
            fields = (
                delivery["tracking_number"],
                delivery["product_name"],
                delivery["shopping_platform"],
                delivery["product_category"],
                delivery["order_date"],
                delivery["expected_delivery_date"],
                delivery["actual_delivery_date"],
                delivery["order_notes"],
                delivery["recipient"],
                delivery["destination"],
                delivery["carrier"],
                delivery["eta"],
                delivery["status"],
                delivery["delay_days"],
            )
            writer.writerow([csv_safe(value) for value in fields])
        return Response(
            content="\ufeff" + output.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=smart-delivery-report.csv"},
        )

    @app.get("/api/reports/deliveries.pdf", tags=["reports"])
    def export_deliveries_pdf(
        request: Request,
        status_filter: DeliveryFilter | None = Query(default=None, alias="status"),
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> Response:
        with database(request.app.state.database_path) as connection:
            deliveries = get_deliveries(
                connection, date.today().isoformat(), int(user["id"]), status_filter=status_filter
            )
        content = generate_pdf_report("Smart Delivery Tracker - Delivery History", deliveries)
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=smart-delivery-history.pdf"},
        )

    @app.get("/api/reports/deliveries/{tracking_number}.pdf", tags=["reports"])
    def export_delivery_pdf(
        tracking_number: str,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> Response:
        with database(request.app.state.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM deliveries WHERE tracking_number = ? AND user_id = ?",
                (tracking_number, user["id"]),
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        delivery = serialize_delivery(row, date.today().isoformat())
        content = generate_pdf_report(
            f"Delivery Evidence - {tracking_number}",
            [delivery],
        )
        return Response(
            content=content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="delivery-{safe_filename(tracking_number)}.pdf"'
                )
            },
        )

    @app.get("/api/complaints/{tracking_number}", tags=["reports"])
    def get_complaint_summary(
        tracking_number: str,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> dict[str, object]:
        today = date.today().isoformat()
        with database(request.app.state.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM deliveries WHERE tracking_number = ? AND user_id = ?",
                (tracking_number, user["id"]),
            ).fetchone()
            deliveries = get_deliveries(connection, today, int(user["id"]))
        if row is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        order = serialize_delivery(row, today)
        if int(order["delay_days"] or 0) <= 0:
            raise HTTPException(
                status_code=409,
                detail="A complaint summary is available after this order is recorded as delayed.",
            )
        return {
            "order": order,
            **build_complaint_summary(order, deliveries),
        }

    @app.get("/api/reports/complaints/{tracking_number}.pdf", tags=["reports"])
    def export_complaint_pdf(
        tracking_number: str,
        request: Request,
        user: dict[str, int | str] = Depends(authenticated_user),
    ) -> Response:
        today = date.today().isoformat()
        with database(request.app.state.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM deliveries WHERE tracking_number = ? AND user_id = ?",
                (tracking_number, user["id"]),
            ).fetchone()
            deliveries = get_deliveries(connection, today, int(user["id"]))
        if row is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        order = serialize_delivery(row, today)
        if int(order["delay_days"] or 0) <= 0:
            raise HTTPException(
                status_code=409,
                detail="A complaint report is available after this order is recorded as delayed.",
            )
        complaint = build_complaint_summary(order, deliveries)
        supporting_orders = [order, *complaint["previous_delayed_orders"]]
        content = generate_pdf_report(
            f"Complaint Evidence - {tracking_number}",
            supporting_orders,
            str(complaint["summary"]),
        )
        return Response(
            content=content,
            media_type="application/pdf",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="complaint-evidence-{safe_filename(tracking_number)}.pdf"'
                )
            },
        )

    app.mount("/", StaticFiles(directory=APP_DIR, html=True), name="frontend")
    return app


def create_tracking_number() -> str:
    return f"ST-{secrets.token_hex(4).upper()}"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived_key = derive_password_key(password, salt)
    return f"scrypt$16384$8$1${salt.hex()}${derived_key.hex()}"


def derive_password_key(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=64,
        maxmem=64 * 1024 * 1024,
    )


def verify_password(password: str, password_hash: str) -> bool:
    try:
        algorithm, n, r, p, salt_hex, key_hex = password_hash.split("$")
        if algorithm != "scrypt" or (n, r, p) != ("16384", "8", "1"):
            return False
        expected = bytes.fromhex(key_hex)
        actual = derive_password_key(password, bytes.fromhex(salt_hex))
    except (ValueError, TypeError):
        return False
    return secrets.compare_digest(actual, expected)


def authenticated_user(request: Request) -> dict[str, int | str]:
    session_token = request.cookies.get(SESSION_COOKIE)
    if not session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    now = utc_now()
    with database(request.app.state.database_path) as connection:
        row = connection.execute(
            """
            SELECT users.id, users.name, users.email, sessions.csrf_token_hash
            FROM sessions
            JOIN users ON users.id = sessions.user_id
            WHERE sessions.token_hash = ? AND sessions.expires_at > ?
            """,
            (digest_token(session_token), now),
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session has expired. Please sign in again.",
        )
    return dict(row)


def verify_csrf(request: Request, user: dict[str, int | str]) -> None:
    cookie_token = request.cookies.get(CSRF_COOKIE, "")
    header_token = request.headers.get("X-CSRF-Token", "")
    expected_hash = user["csrf_token_hash"]
    if (
        not cookie_token
        or not header_token
        or not secrets.compare_digest(cookie_token, header_token)
        or not secrets.compare_digest(digest_token(header_token), str(expected_hash))
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token is missing or invalid.",
        )


def public_user(user: dict[str, int | str]) -> dict[str, int | str]:
    return {"id": user["id"], "name": user["name"], "email": user["email"]}


def set_auth_cookies(
    response: Response,
    request: Request,
    session_token: str,
    csrf_token: str,
) -> None:
    secure = request.url.scheme == "https"
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=False,
        secure=secure,
        samesite="strict",
        path="/",
    )


def clear_auth_cookies(response: Response, request: Request) -> None:
    secure = request.url.scheme == "https"
    response.delete_cookie(SESSION_COOKIE, httponly=True, secure=secure, samesite="strict", path="/")
    response.delete_cookie(CSRF_COOKIE, httponly=False, secure=secure, samesite="strict", path="/")


_DUMMY_SALT = bytes.fromhex("9c2e74a5138f4d9a0b613ec845a772d1")
DUMMY_PASSWORD_HASH = (
    "scrypt$16384$8$1$"
    f"{_DUMMY_SALT.hex()}${derive_password_key('invalid-login-password', _DUMMY_SALT).hex()}"
)


def report_text(value: str) -> str:
    return unicodedata.normalize("NFKD", value).encode("latin-1", "replace").decode("latin-1")


def safe_filename(value: str) -> str:
    safe = "".join(
        character
        for character in value
        if character.isascii() and (character.isalnum() or character in "-_.")
    )
    return safe or "order"


def csv_safe(value: object | None) -> str:
    text = str(value) if value is not None else ""
    if text.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")):
        return f"'{text}"
    return text


app = create_app()
