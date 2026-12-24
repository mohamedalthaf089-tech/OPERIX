import asyncio
import csv
import io
import logging
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal, Optional

from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles

from auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_roles,
    security,
    verify_password,
)
from database import db_session, fold
from hosting import STREAM_SECONDS
from limits import AttemptLimiter, visitor_address
from routes_modules import router as modules_router
from schemas import (
    ContactInquiry,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RecordId,
    RegisterRequest,
    ResetPasswordRequest,
    UserAccessUpdate,
    explain_error,
)
from seed import seed_database
from services import (
    broadcaster,
    count_workforce,
    generate_ai_insights,
    log_activity,
    raise_overdue_alerts,
    utc_now_iso,
)

logger = logging.getLogger("uvicorn.error")

OVERDUE_CHECK_SECONDS = 300

# Wrong passwords are counted three ways. The first is what someone mistyping their own password runs into.
# It goes by email and address together, so a stranger's guesses don't lock out the owner. The other two stop
# guessing that is spread over many addresses or many accounts.
wrong_by_person = AttemptLimiter(5, minutes=15, what="wrong passwords")
wrong_by_email = AttemptLimiter(50, minutes=15, what="wrong passwords")
wrong_by_address = AttemptLimiter(50, minutes=15, what="wrong passwords")
public_forms = AttemptLimiter(10, minutes=10, what="requests")

# Checked when there is no account for an email, so the answer takes as long as for a wrong password.
NO_ACCOUNT_HASH = hash_password(secrets.token_urlsafe())


async def watch_overdue_records():
    """Orders and follow-ups become overdue just by time passing, so keep checking while the server runs."""
    while True:
        try:
            with db_session() as conn:
                alerts = raise_overdue_alerts(conn)
            for alert in alerts:
                await broadcaster.publish("notification_created", alert)
        except Exception:
            # One failed check (such as a locked database) must not end the checks for good.
            logger.exception("Overdue check failed; trying again in %s seconds.", OVERDUE_CHECK_SECONDS)
        await asyncio.sleep(OVERDUE_CHECK_SECONDS)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    seed_database(force=False)
    watcher = asyncio.create_task(watch_overdue_records())
    yield
    watcher.cancel()


app = FastAPI(
    title="OPERIX Enterprise Operations API",
    version="1.0.0",
    description="Optimize. Connect. Operate.",
    lifespan=lifespan,
    max_body_size=64 * 1024,  # the longest form has a few thousand characters
)

# There is no CORS setup on purpose: the app's own pages don't need it, and it would let other websites in.
app.include_router(modules_router)


@app.exception_handler(RequestValidationError)
async def explain_invalid_input(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # The standard reply repeats the input, which crashes on infinity, and doesn't say which field is wrong.
    errors = [{"loc": e["loc"], "type": e["type"], "msg": explain_error(e)} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


def limit_public_form(request: Request) -> None:
    """For the forms that anyone can send without signing in."""
    public_forms.count(f"{request.url.path} {visitor_address(request)}")


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "OPERIX API", "timestamp": utc_now_iso()}


@app.post("/api/public/contact", dependencies=[Depends(limit_public_form)])
def submit_contact(body: ContactInquiry):
    with db_session() as conn:
        biz = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()
        if biz:
            log_activity(
                conn,
                biz["id"],
                None,
                "Contact form",
                "PUBLIC_CONTACT_INQUIRY",
                "contact",
                None,
                f"{body.name} from {body.company} ({body.email}): {body.message[:140]}",
            )
    return {
        "received": True,
        "message": "Thank you. Your inquiry has been logged in the OPERIX workspace.",
        "timestamp": utc_now_iso(),
    }


# ---------------------------------------------------------------------------
# AUTHENTICATION & RBAC
# ---------------------------------------------------------------------------
@app.post("/api/auth/login")
def login(body: LoginRequest, request: Request):
    email = body.email.lower()
    address = visitor_address(request)
    person = f"{address} {email}"
    # Count the try before checking it, and take it back if the password is right. That way guesses that are
    # all sent at the same moment are counted too.
    wrong_by_person.count(person)
    wrong_by_email.count(email)
    wrong_by_address.count(address)

    with db_session() as conn:
        row = conn.execute(
            """
            SELECT u.*, b.name AS business_name, b.industry AS business_industry
            FROM users u
            JOIN businesses b ON b.id = u.business_id
            WHERE LOWER(u.email) = ?
            """,
            (email,),
        ).fetchone()
    password_is_right = verify_password(body.password, row["password_hash"] if row else NO_ACCOUNT_HASH)
    if not row or not password_is_right:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    wrong_by_person.clear(person)
    wrong_by_email.take_back(email)
    wrong_by_address.take_back(address)

    if not row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account doesn't have access yet, or its access was removed. Ask an administrator to allow it in Settings.",
        )

    token = create_access_token(row["id"], row["email"], row["role"], row["business_id"], row["password_hash"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": row["id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "role": row["role"],
            "department": row["department"],
            "business_id": row["business_id"],
            "business_name": row["business_name"],
            "business_industry": row["business_industry"],
        },
    }


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED, dependencies=[Depends(limit_public_form)])
def register(body: RegisterRequest):
    """
    Anyone who can open the page can sign up, so this only asks for an account: it is always staff,
    and has no access until an administrator allows it.
    """
    email_norm = body.email.lower()
    now = utc_now_iso()
    with db_session() as conn:
        existing = conn.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email_norm,)).fetchone()
        if existing:
            raise HTTPException(status_code=400, detail="An account with this email already exists.")
        biz = conn.execute("SELECT id FROM businesses LIMIT 1").fetchone()
        if not biz:
            raise HTTPException(status_code=500, detail="Workspace not initialized.")

        cur = conn.execute(
            """
            INSERT INTO users (
                business_id, email, full_name, password_hash, role, department, is_active, created_at
            ) VALUES (?, ?, ?, ?, 'staff', ?, 0, ?)
            """,
            (biz["id"], email_norm, body.full_name, hash_password(body.password), body.department, now),
        )
        uid = cur.lastrowid
        log_activity(
            conn,
            biz["id"],
            uid,
            "Sign-up form",
            "USER_REGISTERED",
            "user",
            uid,
            f"{body.full_name} ({email_norm}) asked for an account. An administrator needs to allow it.",
        )
    return {"message": "Account created. An administrator needs to allow it before you can sign in."}


@app.post("/api/auth/forgot-password", dependencies=[Depends(limit_public_form)])
def forgot_password(body: ForgotPasswordRequest):
    email_norm = body.email.lower()
    reset_token = secrets.token_urlsafe(24)
    expires = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
    with db_session() as conn:
        user = conn.execute("SELECT id, email FROM users WHERE LOWER(email) = ?", (email_norm,)).fetchone()
        if user:
            conn.execute(
                "UPDATE users SET reset_token = ?, reset_token_expires_at = ? WHERE id = ?",
                (reset_token, expires, user["id"]),
            )
    if user:
        # Anyone can ask to reset anyone's password, so the code must never be in the reply. There is
        # no email server to send it with, so only whoever runs the backend gets to see it.
        logger.warning("Password reset code for %r (works for 30 minutes): %s", user["email"], reset_token)
    # The same reply either way, so it doesn't reveal which emails have accounts.
    return {
        "sent": True,
        "message": (
            "If that email has an account, its reset code is now in the terminal window where the backend runs. "
            "Ask whoever runs OPERIX for it. It works for 30 minutes."
        ),
    }


@app.post("/api/auth/reset-password")
def reset_password(body: ResetPasswordRequest, request: Request):
    now_iso = datetime.now(timezone.utc).isoformat()
    with db_session() as conn:
        user = conn.execute(
            "SELECT id, email, reset_token_expires_at FROM users WHERE reset_token = ?",
            (body.token,),
        ).fetchone()
        if not user or not user["reset_token_expires_at"] or user["reset_token_expires_at"] < now_iso:
            raise HTTPException(status_code=400, detail="That reset code is wrong or has expired.")
        conn.execute(
            "UPDATE users SET password_hash = ?, reset_token = NULL, reset_token_expires_at = NULL WHERE id = ?",
            (hash_password(body.new_password), user["id"]),
        )
    email = user["email"].lower()
    wrong_by_person.clear(f"{visitor_address(request)} {email}")
    wrong_by_email.clear(email)
    return {"reset": True, "message": "Password updated successfully. You can now sign in."}


@app.get("/api/auth/me")
def get_me(user: dict = Depends(get_current_user)):
    return {"user": user}


@app.patch("/api/auth/profile")
def update_profile(body: ProfileUpdateRequest, user: dict = Depends(get_current_user)):
    updates = {k: v for k, v in body.model_dump(exclude_none=True).items() if v != user[k]}
    if updates:
        with db_session() as conn:
            if "full_name" in updates:
                # The activity list shows names, so taking a colleague's would make them look responsible.
                others = conn.execute(
                    "SELECT full_name FROM users WHERE business_id = ? AND id != ?",
                    (user["business_id"], user["id"]),
                ).fetchall()
                if fold(updates["full_name"]) in [fold(o["full_name"]) for o in others]:
                    raise HTTPException(status_code=400, detail="Someone else already uses that name.")
            set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
            conn.execute(f"UPDATE users SET {set_clause} WHERE id = ?", [*updates.values(), user["id"]])
            changes = " and ".join(f"{k.replace('_', ' ')} from '{user[k]}' to '{v}'" for k, v in updates.items())
            log_activity(
                conn,
                user["business_id"],
                user["id"],
                user["full_name"],
                "PROFILE_UPDATED",
                "user",
                user["id"],
                f"Changed their {changes}.",
            )
    return get_me(get_current_user_by_id(user["id"]))


def get_current_user_by_id(user_id: int) -> dict:
    with db_session() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.business_id, u.email, u.full_name, u.role, u.department, u.is_active,
                   b.name AS business_name, b.industry AS business_industry
            FROM users u
            JOIN businesses b ON b.id = u.business_id
            WHERE u.id = ?
            """,
            (user_id,),
        ).fetchone()
    return dict(row)


@app.get("/api/users")
def list_users(user: dict = Depends(require_roles(["administrator"]))):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, email, full_name, role, department, is_active, created_at FROM users WHERE business_id = ? ORDER BY id ASC",
            (user["business_id"],),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@app.patch("/api/users/{user_id}")
async def update_user_access(
    user_id: RecordId,
    body: UserAccessUpdate,
    user: dict = Depends(require_roles(["administrator"])),
):
    if user_id == user["id"]:
        # Also means there is always an administrator left.
        raise HTTPException(status_code=400, detail="You can't change your own access. Ask another administrator.")
    updates = body.model_dump(exclude_none=True)
    with db_session() as conn:
        if updates:
            set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
            conn.execute(
                f"UPDATE users SET {set_clause} WHERE id = ? AND business_id = ?",
                [*updates.values(), user_id, user["business_id"]],
            )
        row = conn.execute(
            "SELECT id, email, full_name, role, department, is_active, created_at FROM users WHERE id = ? AND business_id = ?",
            (user_id, user["business_id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="User not found.")
        if updates:
            log_activity(
                conn,
                user["business_id"],
                user["id"],
                user["full_name"],
                "USER_ACCESS_UPDATED",
                "user",
                user_id,
                f"Updated {row['full_name']}: {row['role']}, access {'allowed' if row['is_active'] else 'removed'}.",
            )
    await broadcaster.publish("user_access_updated", {"user_id": user_id})
    return {"user": dict(row)}


# ---------------------------------------------------------------------------
# REAL-TIME SSE STREAM
# ---------------------------------------------------------------------------
@app.get("/api/events/stream", dependencies=[Depends(get_current_user)])
async def event_stream(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)):
    q = broadcaster.subscribe()

    async def generator():
        try:
            yield f"data: {{\"type\": \"connected\", \"timestamp\": \"{utc_now_iso()}\"}}\n\n"
            started = time.monotonic()
            while STREAM_SECONDS is None or time.monotonic() - started < STREAM_SECONDS:
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=20.0)
                    if msg is None:
                        return
                    line = f"data: {msg}\n\n"
                except asyncio.TimeoutError:
                    line = f": keepalive {utc_now_iso()}\n\n"
                try:
                    # A stream can stay open for hours, so check that the session is still good.
                    get_current_user(credentials)
                except HTTPException:
                    return
                yield line
        finally:
            broadcaster.unsubscribe(q)

    return StreamingResponse(generator(), media_type="text/event-stream")


# ---------------------------------------------------------------------------
# MAIN OPERATIONS DASHBOARD
# ---------------------------------------------------------------------------
@app.get("/api/dashboard/summary")
def dashboard_summary(
    category: str = Query(default="All"),
    search: str = Query(default=""),
    days: int = Query(default=14, ge=1, le=90),
    user: dict = Depends(get_current_user),
):
    bid = user["business_id"]
    today_str = date.today().isoformat()
    first_day = (date.today() - timedelta(days=days - 1)).isoformat()

    with db_session() as conn:
        prod_where = "business_id = ?"
        prod_params: list = [bid]
        if category and category != "All":
            prod_where += " AND category = ?"
            prod_params.append(category)
        if search:
            prod_where += " AND contains(?, name, sku)"
            prod_params.append(search)

        prod_stats = conn.execute(
            f"SELECT COUNT(*) AS total_products, COALESCE(SUM(quantity * unit_price), 0) AS inventory_value FROM products WHERE {prod_where}",
            prod_params,
        ).fetchone()

        low_stock_items = conn.execute(
            f"SELECT id, name, sku, category, quantity, reorder_threshold, unit FROM products WHERE {prod_where} AND quantity < reorder_threshold ORDER BY (reorder_threshold - quantity) DESC",
            prod_params,
        ).fetchall()

        active_customers = conn.execute(
            "SELECT COUNT(*) AS cnt FROM customers WHERE business_id = ? AND status IN ('active', 'prospect', 'lead')",
            (bid,),
        ).fetchone()["cnt"]

        overdue_followups = conn.execute(
            "SELECT id, company_name, contact_name, enquiry_topic, follow_up_date, status, estimated_value FROM customers WHERE business_id = ? AND status IN ('lead', 'prospect', 'at_risk') AND follow_up_date < ? ORDER BY follow_up_date ASC",
            (bid, today_str),
        ).fetchall()

        total_employees = count_workforce(conn, bid, today_str)

        present_today = conn.execute(
            "SELECT COUNT(*) AS cnt FROM attendance WHERE business_id = ? AND attendance_date = ? AND status IN ('present', 'late', 'half_day')",
            (bid, today_str),
        ).fetchone()["cnt"]

        pending_orders = conn.execute(
            "SELECT COUNT(*) AS cnt FROM orders WHERE business_id = ? AND status != 'delivered'",
            (bid,),
        ).fetchone()["cnt"]

        delayed_shipments = conn.execute(
            "SELECT COUNT(*) AS cnt FROM orders WHERE business_id = ? AND (status = 'delayed' OR (status != 'delivered' AND expected_delivery_date < ?))",
            (bid, today_str),
        ).fetchone()["cnt"]

        active_alerts = conn.execute(
            "SELECT COUNT(*) AS cnt FROM notifications WHERE business_id = ? AND is_resolved = 0",
            (bid,),
        ).fetchone()["cnt"]

        # Charts. Times are stored in UTC, so a move at 02:00 in India would otherwise land on the day before.
        inv_movement = conn.execute(
            """
            SELECT DATE(created_at, 'localtime') AS day,
                   SUM(CASE WHEN quantity_delta > 0 THEN quantity_delta ELSE 0 END) AS stock_in,
                   SUM(CASE WHEN quantity_delta < 0 THEN ABS(quantity_delta) ELSE 0 END) AS stock_out
            FROM inventory_transactions
            WHERE business_id = ? AND DATE(created_at, 'localtime') >= ?
            GROUP BY day
            ORDER BY day ASC
            """,
            (bid, first_day),
        ).fetchall()

        attendance_chart = conn.execute(
            """
            SELECT * FROM (
                SELECT attendance_date AS day,
                       SUM(CASE WHEN status = 'present' THEN 1 ELSE 0 END) AS present,
                       SUM(CASE WHEN status = 'late' THEN 1 ELSE 0 END) AS late,
                       SUM(CASE WHEN status = 'half_day' THEN 1 ELSE 0 END) AS half_day,
                       SUM(CASE WHEN status = 'absent' THEN 1 ELSE 0 END) AS absent
                FROM attendance
                WHERE business_id = ?
                GROUP BY attendance_date
                ORDER BY attendance_date DESC
                LIMIT 14
            )
            ORDER BY day ASC
            """,
            (bid,),
        ).fetchall()

        customer_pipeline = conn.execute(
            """
            SELECT status, COUNT(*) AS count, COALESCE(SUM(estimated_value), 0) AS value
            FROM customers
            WHERE business_id = ?
            GROUP BY status
            """,
            (bid,),
        ).fetchall()

        order_status_chart = conn.execute(
            """
            SELECT status, COUNT(*) AS count
            FROM orders
            WHERE business_id = ?
            GROUP BY status
            """,
            (bid,),
        ).fetchall()

        recent_activity = conn.execute(
            "SELECT * FROM activity_logs WHERE business_id = ? ORDER BY created_at DESC, id DESC LIMIT 12",
            (bid,),
        ).fetchall()

        categories = [
            r["category"]
            for r in conn.execute(
                "SELECT DISTINCT category FROM products WHERE business_id = ? ORDER BY category",
                (bid,),
            ).fetchall()
        ]

    summary: dict[str, Any] = {
        "last_updated": utc_now_iso(),
        "data_mode": "Live SQLite Database (with clearly tagged initial demonstration baseline)",
        "kpis": {
            "total_products": prod_stats["total_products"],
            "inventory_value": round(prod_stats["inventory_value"], 2),
            "active_customers": active_customers,
            "total_employees": total_employees,
            "present_today": present_today,
            "pending_orders": pending_orders,
            "delayed_shipments": delayed_shipments,
            "active_alerts": active_alerts,
        },
        "charts": {
            "inventory_movement": [dict(r) for r in inv_movement],
            "employee_attendance": [dict(r) for r in attendance_chart],
            "customer_pipeline": [dict(r) for r in customer_pipeline],
            "order_status": [dict(r) for r in order_status_chart],
        },
        "low_stock_alerts": [dict(r) for r in low_stock_items],
        "overdue_followups": [dict(r) for r in overdue_followups],
        "recent_activity": [dict(r) for r in recent_activity],
        "categories": categories,
    }
    if user["role"] == "staff":
        # These belong to screens that staff don't have.
        for name in ("inventory_value", "total_employees", "pending_orders", "delayed_shipments"):
            del summary["kpis"][name]
        for name in ("customer_pipeline", "order_status"):
            del summary["charts"][name]
    return summary


# ---------------------------------------------------------------------------
# AI-POWERED BUSINESS INTELLIGENCE & ANALYTICS
# ---------------------------------------------------------------------------
@app.get("/api/ai/insights")
def get_ai_insights(user: dict = Depends(require_roles(["administrator", "manager"]))):
    with db_session() as conn:
        return generate_ai_insights(conn, user["business_id"])


@app.get("/api/analytics")
def get_analytics(
    category: str = Query(default="All"),
    department: str = Query(default="All"),
    days: int = Query(default=30, ge=1, le=365),
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    bid = user["business_id"]
    first_day = (date.today() - timedelta(days=days - 1)).isoformat()
    with db_session() as conn:
        # Everything there is to pick from, also while a filter is on
        categories = conn.execute(
            "SELECT DISTINCT category FROM products WHERE business_id = ? ORDER BY category", (bid,)
        ).fetchall()
        departments = conn.execute(
            "SELECT DISTINCT department FROM employees WHERE business_id = ? ORDER BY department", (bid,)
        ).fetchall()

        inv_by_cat = conn.execute(
            """
            SELECT category, COUNT(*) AS sku_count, SUM(quantity) AS total_units,
                   ROUND(SUM(quantity * unit_price), 2) AS total_value
            FROM products
            WHERE business_id = ? AND (? = 'All' OR category = ?)
            GROUP BY category
            ORDER BY total_value DESC
            """,
            (bid, category, category),
        ).fetchall()

        emp_by_dept = conn.execute(
            """
            SELECT e.department,
                   COUNT(DISTINCT e.id) AS headcount,
                   SUM(CASE WHEN a.status IN ('present', 'late', 'half_day') THEN 1 ELSE 0 END) AS present_records,
                   SUM(CASE WHEN a.status = 'absent' THEN 1 ELSE 0 END) AS absent_records
            FROM employees e
            LEFT JOIN attendance a ON a.employee_id = e.id AND a.attendance_date >= ?
            WHERE e.business_id = ? AND (? = 'All' OR e.department = ?)
            GROUP BY e.department
            """,
            (first_day, bid, department, department),
        ).fetchall()

        crm_pipeline = conn.execute(
            """
            SELECT status, COUNT(*) AS accounts, ROUND(SUM(estimated_value), 2) AS pipeline_value
            FROM customers
            WHERE business_id = ?
            GROUP BY status
            """,
            (bid,),
        ).fetchall()

        supply_chain = conn.execute(
            """
            SELECT status, COUNT(*) AS order_count, ROUND(SUM(total_amount), 2) AS total_spend
            FROM orders
            WHERE business_id = ? AND DATE(created_at, 'localtime') >= ?
            GROUP BY status
            """,
            (bid, first_day),
        ).fetchall()

    return {
        "generated_at": utc_now_iso(),
        "categories": [r["category"] for r in categories],
        "departments": [r["department"] for r in departments],
        "inventory_by_category": [dict(r) for r in inv_by_cat],
        "attendance_by_department": [dict(r) for r in emp_by_dept],
        "crm_pipeline": [dict(r) for r in crm_pipeline],
        "supply_chain_spend": [dict(r) for r in supply_chain],
    }


# Amounts are stored in dollars, while the screens show them in the currency each person picked.
CSV_REPORTS = {
    "inventory": (
        ["SKU", "Product Name", "Category", "Quantity", "Reorder Threshold", "Unit Price (USD)", "Location", "Updated At"],
        """
        SELECT sku, name, category, quantity, reorder_threshold, ROUND(unit_price, 2), location, updated_at
        FROM products WHERE business_id = ?
        """,
    ),
    "customers": (
        ["Company", "Contact", "Email", "Phone", "Status", "Enquiry Topic", "Follow-Up Date", "Estimated Value (USD)"],
        """
        SELECT company_name, contact_name, email, phone, status, enquiry_topic, follow_up_date, ROUND(estimated_value, 2)
        FROM customers WHERE business_id = ?
        """,
    ),
    "orders": (
        ["Order Number", "Title", "Status", "Total Amount (USD)", "Order Date", "Expected Delivery", "Carrier", "Tracking Code"],
        """
        SELECT order_number, title, status, ROUND(total_amount, 2), order_date, expected_delivery_date, carrier, tracking_code
        FROM orders WHERE business_id = ?
        """,
    ),
    "attendance": (
        ["Employee ID", "Name", "Department", "Designation", "Date", "Status", "Check-In", "Check-Out"],
        """
        SELECT e.employee_code, e.full_name, e.department, e.designation, a.attendance_date, a.status, a.check_in, a.check_out
        FROM employees e LEFT JOIN attendance a ON a.employee_id = e.id
        WHERE e.business_id = ? ORDER BY a.attendance_date DESC
        """,
    ),
}


def csv_cell(value: Any) -> Any:
    """Excel runs text that starts like a formula. A quote in front makes it plain text; numbers stay as they are."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")):
        return f"'{value}"
    return value


@app.get("/api/reports/export/csv")
def export_report_csv(
    report_type: Literal["inventory", "customers", "orders", "attendance"] = Query(default="inventory"),
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    columns, query = CSV_REPORTS[report_type]
    with db_session() as conn:
        rows = conn.execute(query, (user["business_id"],)).fetchall()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    writer.writerows([csv_cell(value) for value in row] for row in rows)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="operix-{report_type}-report.csv"'},
    )


FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
