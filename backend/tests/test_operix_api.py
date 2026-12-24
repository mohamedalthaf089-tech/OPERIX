import asyncio
import csv
import io
import json
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_operix.db"
    os.environ["OPERIX_DB_PATH"] = str(db_file)
    # Re-import database module with new path
    import importlib
    import database
    importlib.reload(database)
    import seed
    importlib.reload(seed)
    import main
    importlib.reload(main)

    seed.seed_database(force=True)
    with TestClient(main.app) as c:
        yield c


def _login(client: TestClient, email: str, password: str) -> dict:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def manager(client):
    return _login(client, "manager@operix.io", "OperixManager!2026")


@pytest.fixture()
def admin(client):
    return _login(client, "admin@operix.io", "OperixAdmin!2026")


@pytest.fixture()
def staff(client):
    return _login(client, "staff@operix.io", "OperixStaff!2026")


NEW_PERSON = {
    "email": "new.person@example.com",
    "full_name": "New Person",
    "password": "a-long-passphrase",
    "department": "Operations",
}

CUSTOMER = {
    "company_name": "Émile & Fils",
    "contact_name": "Émile Roux",
    "email": "emile@example.com",
    "phone": "+33-1-5550-0000",
    "enquiry_topic": "Spare parts",
    "follow_up_date": "2090-01-01",
}
PRODUCT = {"name": "Test part", "sku": "TEST-1", "category": "Testing", "quantity": 1, "unit_price": 1, "reorder_threshold": 0}
ORDER = {"order_number": "PO-TEST-1", "title": "Test order", "items_summary": "1x", "total_amount": 1, "expected_delivery_date": "2090-01-01"}


def _activity(client: TestClient, admin: dict) -> list:
    return client.get("/api/dashboard/summary", headers=admin).json()["recent_activity"]


def _insight(client: TestClient, headers: dict, insight_id: str) -> dict:
    insights = client.get("/api/ai/insights", headers=headers).json()["insights"]
    return next(i for i in insights if i["id"] == insight_id)


def _find_account(client: TestClient, admin: dict, email: str) -> dict:
    accounts = client.get("/api/users", headers=admin).json()["items"]
    return next(a for a in accounts if a["email"] == email)


def test_auth_and_rbac(client: TestClient):
    staff_hdrs = _login(client, "staff@operix.io", "OperixStaff!2026")
    mgr_hdrs = _login(client, "manager@operix.io", "OperixManager!2026")
    admin_hdrs = _login(client, "admin@operix.io", "OperixAdmin!2026")

    # Staff cannot delete products
    r = client.delete("/api/inventory/products/1", headers=staff_hdrs)
    assert r.status_code == 403

    # Manager cannot access admin-only user list
    r = client.get("/api/users", headers=mgr_hdrs)
    assert r.status_code == 403

    # Admin can access user list
    r = client.get("/api/users", headers=admin_hdrs)
    assert r.status_code == 200
    assert len(r.json()["items"]) >= 3


def test_end_to_end_inventory_alert_dashboard_ai_workflow(client: TestClient):
    mgr_hdrs = _login(client, "manager@operix.io", "OperixManager!2026")

    # 1. Manager checks product 1 (CNC Titanium Spindle Shaft: qty=42, threshold=15)
    prods = client.get("/api/inventory/products", headers=mgr_hdrs).json()["items"]
    spindle = next(p for p in prods if p["sku"] == "OPX-CNC-101")
    assert spindle["quantity"] == 42

    # 2. Manager performs stock-out of 30 units -> qty becomes 12 (< 15 threshold)
    resp = client.post(
        f"/api/inventory/products/{spindle['id']}/stock",
        json={"transaction_type": "stock_out", "quantity": 30, "reason": "Urgent Line 1 assembly"},
        headers=mgr_hdrs,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["product"]["quantity"] == 12
    assert data["alert"] is not None
    assert "Low Stock" in data["alert"]["title"]

    # 3. Second stock-out of 2 units -> qty becomes 10; should NOT create duplicate unresolved alert
    resp2 = client.post(
        f"/api/inventory/products/{spindle['id']}/stock",
        json={"transaction_type": "stock_out", "quantity": 2, "reason": "QA sample"},
        headers=mgr_hdrs,
    )
    assert resp2.status_code == 200
    assert resp2.json()["alert"] is None  # deduplicated!

    notifs = client.get("/api/notifications", headers=mgr_hdrs).json()["items"]
    spindle_alerts = [n for n in notifs if n["related_entity_type"] == "product" and n["related_entity_id"] == spindle["id"]]
    assert len(spindle_alerts) == 1

    # 4. Dashboard refreshes and reflects low-stock item
    dash = client.get("/api/dashboard/summary", headers=mgr_hdrs).json()
    low_skus = [i["sku"] for i in dash["low_stock_alerts"]]
    assert "OPX-CNC-101" in low_skus

    # 5. AI insights reflect actual database state
    insights = client.get("/api/ai/insights", headers=mgr_hdrs).json()
    assert insights["data_source"] == "live_database"
    assert len(insights["insights"]) >= 3

    # 6. Replenishing stock above threshold resolves the alert
    replenish = client.post(
        f"/api/inventory/products/{spindle['id']}/stock",
        json={"transaction_type": "stock_in", "quantity": 20, "reason": "Emergency restock"},
        headers=mgr_hdrs,
    )
    assert replenish.status_code == 200
    assert replenish.json()["product"]["quantity"] == 30
    notifs_after = client.get("/api/notifications", headers=mgr_hdrs).json()["items"]
    spindle_alerts_after = [n for n in notifs_after if n["related_entity_type"] == "product" and n["related_entity_id"] == spindle["id"]]
    assert len(spindle_alerts_after) == 0


def test_attendance_correction_and_csv_export(client: TestClient):
    mgr_hdrs = _login(client, "manager@operix.io", "OperixManager!2026")

    # Correct attendance for employee 1
    r = client.post(
        "/api/employees/attendance",
        json={"employee_id": 1, "action": "correct", "status": "present", "check_in": "08:30", "notes": "Badge reader sync"},
        headers=mgr_hdrs,
    )
    assert r.status_code == 200
    assert r.json()["attendance"]["corrected_by"] is not None

    report = client.get("/api/employees/attendance/report", headers=mgr_hdrs).json()
    assert len(report["correction_logs"]) >= 1

    csv_resp = client.get("/api/reports/export/csv?report_type=inventory", headers=mgr_hdrs)
    assert csv_resp.status_code == 200
    assert "OPX-CNC-101" in csv_resp.text


def test_duplicate_codes_are_rejected_in_any_letter_case(client: TestClient, manager: dict):
    product = {"name": "Copy", "sku": "opx-cnc-101", "category": "Machining", "quantity": 1, "unit_price": 1, "reorder_threshold": 0}
    employee = {"employee_code": "emp-1001", "full_name": "Copy", "email": "c@example.com", "department": "Quality", "designation": "Tester"}
    order = {"order_number": "po-2026-8841", "title": "Copy", "items_summary": "1x", "total_amount": 1, "expected_delivery_date": "2099-01-01"}

    for path, body in [
        ("/api/inventory/products", product),
        ("/api/employees", employee),
        ("/api/supply-chain/orders", order),
    ]:
        r = client.post(path, json=body, headers=manager)
        assert r.status_code == 400, r.text
        assert "already exists" in r.json()["detail"]


def test_product_supplier_can_be_cleared(client: TestClient, manager: dict):
    product = client.get("/api/inventory/products", headers=manager).json()["items"][0]
    url = f"/api/inventory/products/{product['id']}"
    assert product["supplier_id"] is not None

    # Leaving the field out keeps the supplier; sending null removes it.
    kept = client.put(url, json={"location": "Bay Z"}, headers=manager).json()["product"]
    assert kept["supplier_id"] == product["supplier_id"]
    cleared = client.put(url, json={"supplier_id": None}, headers=manager).json()["product"]
    assert cleared["supplier_id"] is None


def test_attendance_times_are_not_lost_or_invented(client: TestClient, manager: dict):
    emp = client.post(
        "/api/employees",
        json={"employee_code": "EMP-2001", "full_name": "Test Person", "email": "t@example.com", "department": "Quality", "designation": "Tester"},
        headers=manager,
    ).json()["employee"]

    def act(**body):
        return client.post("/api/employees/attendance", json={"employee_id": emp["id"], **body}, headers=manager)

    assert act(action="check_out").status_code == 400
    assert act(action="check_in", check_in="08:30").status_code == 200

    # A second check-in must not replace the real arrival time
    again = act(action="check_in", check_in="19:45")
    assert again.status_code == 400
    assert "08:30" in again.json()["detail"]
    day = act(action="check_out", check_out="17:00").json()["attendance"]
    assert (day["status"], day["check_in"], day["check_out"]) == ("present", "08:30", "17:00")

    # An absent day has no times, and nothing to check out of
    absent = act(action="correct", status="absent", check_in="08:30", check_out="17:00", notes="Was off sick").json()["attendance"]
    assert (absent["check_in"], absent["check_out"]) == (None, None)
    assert act(action="check_out").status_code == 400

    # Someone marked absent can still turn up later
    assert act(action="check_in", check_in="11:00").json()["attendance"]["status"] == "late"


def test_past_due_order_reply_matches_what_was_saved(client: TestClient, manager: dict):
    orders = client.get("/api/supply-chain/orders", headers=manager).json()["items"]
    late = next(o for o in orders if o["order_number"] == "PO-2026-8841")

    reply = client.patch(f"/api/supply-chain/orders/{late['id']}/status", json={"status": "in_transit"}, headers=manager).json()
    saved = client.get("/api/supply-chain/orders", headers=manager).json()["items"]
    assert reply["order"]["status"] == "delayed"
    assert next(o for o in saved if o["id"] == late["id"])["status"] == "delayed"

    done = client.patch(f"/api/supply-chain/orders/{late['id']}/status", json={"status": "delivered"}, headers=manager).json()
    assert done["order"]["status"] == "delivered"


def test_records_that_become_overdue_are_flagged(client: TestClient, manager: dict):
    import database
    import main

    def alerts():
        items = client.get("/api/notifications", headers=manager).json()["items"]
        return {n["title"]: n["created_at"] for n in items}

    before = alerts()
    with database.db_session() as conn:
        conn.execute("UPDATE orders SET expected_delivery_date = '2020-01-01' WHERE order_number = 'PO-2026-8854'")
        conn.execute("UPDATE customers SET follow_up_date = '2020-01-01' WHERE company_name = 'Vanguard Aerospace Parts'")

    # The check runs when the server starts, and then every few minutes
    for _ in range(2):
        with TestClient(main.app) as restarted:
            assert restarted.get("/api/health").status_code == 200

    after = alerts()
    assert set(after) - set(before) == {"Delayed Shipment: PO-2026-8854", "Overdue Follow-up: Vanguard Aerospace Parts"}
    assert len(after) == len(client.get("/api/notifications", headers=manager).json()["items"])  # no duplicates
    assert all(after[title] == created_at for title, created_at in before.items())

    summary = client.get("/api/dashboard/summary", headers=manager).json()
    delayed_in_chart = next(s["count"] for s in summary["charts"]["order_status"] if s["status"] == "delayed")
    assert summary["kpis"]["delayed_shipments"] == delayed_in_chart == 2


def test_attendance_advice_when_nobody_is_recorded(client: TestClient, manager: dict):
    import database

    with database.db_session() as conn:
        conn.execute("DELETE FROM attendance")
    insights = client.get("/api/ai/insights", headers=manager).json()["insights"]
    advice = next(i for i in insights if i["id"] == "insight-hr-attendance")["ai_recommendation"]
    assert "full operational capacity" not in advice
    assert "no attendance record" in advice


def test_attendance_chart_shows_the_latest_days(client: TestClient, manager: dict):
    import database

    today = date.today()
    with database.db_session() as conn:
        conn.execute("DELETE FROM attendance")
        for days_ago in range(20):
            day = (today - timedelta(days=days_ago)).isoformat()
            conn.execute(
                """
                INSERT INTO attendance (business_id, employee_id, attendance_date, status, updated_at)
                SELECT business_id, id, ?, 'present', ? FROM employees
                """,
                (day, day),
            )
    chart = client.get("/api/dashboard/summary", headers=manager).json()["charts"]["employee_attendance"]
    assert [row["day"] for row in chart] == [(today - timedelta(days=n)).isoformat() for n in range(13, -1, -1)]


def test_analytics_period_limits_the_attendance_counted(client: TestClient, manager: dict):
    import database

    with database.db_session() as conn:
        conn.execute("DELETE FROM attendance")
        for days_ago in (0, 40):
            day = (date.today() - timedelta(days=days_ago)).isoformat()
            conn.execute(
                """
                INSERT INTO attendance (business_id, employee_id, attendance_date, status, updated_at)
                SELECT business_id, id, ?, 'present', ? FROM employees
                """,
                (day, day),
            )

    def counted(days):
        rows = client.get(f"/api/analytics?days={days}", headers=manager).json()["attendance_by_department"]
        assert sum(r["headcount"] for r in rows) == 8  # people without records in the period still count
        return sum(r["present_records"] for r in rows)

    assert (counted(7), counted(90)) == (8, 16)


def test_sign_up_cannot_choose_a_role_or_skip_approval(client, admin):
    r = client.post("/api/auth/register", json={**NEW_PERSON, "role": "administrator"})
    assert r.status_code == 201
    assert "access_token" not in r.json()

    account = _find_account(client, admin, NEW_PERSON["email"])
    assert (account["role"], account["is_active"]) == ("staff", 0)

    r = client.post("/api/auth/login", json=NEW_PERSON)
    assert r.status_code == 403
    assert "administrator" in r.json()["detail"]


def test_only_an_administrator_controls_access(client, admin, manager):
    client.post("/api/auth/register", json=NEW_PERSON)
    path = f"/api/users/{_find_account(client, admin, NEW_PERSON['email'])['id']}"

    assert client.patch(path, json={"is_active": True}).status_code == 401
    assert client.patch(path, json={"is_active": True}, headers=manager).status_code == 403

    r = client.patch(path, json={"role": "manager", "is_active": True}, headers=admin)
    assert r.status_code == 200
    person = _login(client, NEW_PERSON["email"], NEW_PERSON["password"])
    assert client.get("/api/auth/me", headers=person).json()["user"]["role"] == "manager"

    # Removing access also ends a session that is already open
    assert client.patch(path, json={"is_active": False}, headers=admin).status_code == 200
    assert client.get("/api/auth/me", headers=person).status_code == 401


def test_administrator_cannot_lock_themselves_out(client, admin):
    own_path = f"/api/users/{client.get('/api/auth/me', headers=admin).json()['user']['id']}"
    assert client.patch(own_path, json={"role": "staff"}, headers=admin).status_code == 400
    assert client.patch(own_path, json={"is_active": False}, headers=admin).status_code == 400
    assert client.get("/api/users", headers=admin).status_code == 200


def test_reset_code_goes_to_the_server_terminal_only(client, caplog):
    email, old_password = "staff@operix.io", "OperixStaff!2026"
    open_session = _login(client, email, old_password)

    known = client.post("/api/auth/forgot-password", json={"email": email})
    code = caplog.messages[-1].split()[-1]
    unknown = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    assert len(code) >= 32
    assert code not in known.text
    # The same reply either way, so it doesn't reveal which emails have accounts
    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())

    reset = {"token": code, "new_password": "a-new-passphrase"}
    assert client.post("/api/auth/reset-password", json=reset).status_code == 200
    assert client.post("/api/auth/reset-password", json=reset).status_code == 400  # a code works once

    # The old password stops working, and so does a session opened with it
    assert client.post("/api/auth/login", json={"email": email, "password": old_password}).status_code == 401
    assert client.get("/api/auth/me", headers=open_session).status_code == 401
    me = client.get("/api/auth/me", headers=_login(client, email, "a-new-passphrase")).json()["user"]
    assert "password_hash" not in me


def test_session_cannot_be_faked_with_the_built_in_key(client):
    import jwt
    from auth import ALGORITHM, SECRET_KEY

    fake = jwt.encode({"sub": "1", "role": "administrator", "exp": 4102444800}, SECRET_KEY, algorithm=ALGORITHM)
    r = client.get("/api/users", headers={"Authorization": f"Bearer {fake}"})
    assert r.status_code == 401


def test_other_websites_cannot_use_the_api(client, admin):
    elsewhere = {"Origin": "https://example.com"}
    assert "access-control-allow-origin" not in client.get("/api/auth/me", headers={**admin, **elsewhere}).headers
    ask_first = {**elsewhere, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    assert "access-control-allow-origin" not in client.options("/api/auth/login", headers=ask_first).headers


def test_signed_out_visitors_cannot_swamp_the_activity_list(client, admin):
    contact = {"name": "Elena Vance", "email": "x@example.com", "company": "Example", "message": "Hello"}
    for change in ({"message": "x" * 5_000}, {"name": "x" * 500}, {"name": "   "}, {"email": "not an email"}):
        assert client.post("/api/public/contact", json={**contact, **change}).status_code == 422
    for change in ({"email": "not an email"}, {"full_name": "   "}, {"department": "x" * 500}):
        assert client.post("/api/auth/register", json={**NEW_PERSON, **change}).status_code == 422
    huge = {**NEW_PERSON, "department": "x" * 3_000_000}
    assert client.post("/api/auth/register", json=huge).status_code == 413

    # What gets through isn't shown as an action by the person it claims to come from
    assert client.post("/api/public/contact", json=contact).status_code == 200
    assert client.post("/api/auth/register", json={**NEW_PERSON, "full_name": "Elena Vance"}).status_code == 201
    newest = _activity(client, admin)[:2]
    assert [a["action"] for a in newest] == ["USER_REGISTERED", "PUBLIC_CONTACT_INQUIRY"]
    assert "Elena Vance" not in [a["actor_name"] for a in newest]

    def last_of_20(path, body):
        return [client.post(path, json=body(n)).status_code for n in range(20)][-1]

    assert last_of_20("/api/public/contact", lambda n: contact) == 429
    assert last_of_20("/api/auth/register", lambda n: {**NEW_PERSON, "email": f"p{n}@example.com"}) == 429
    assert last_of_20("/api/auth/forgot-password", lambda n: {"email": f"p{n}@example.com"}) == 429


def _send_raw(client, method, path, headers, body, **raw):
    """Send numbers that Python's JSON writer refuses, such as 1e999."""
    text = json.dumps(body)[:-1] + "".join(f', "{k}": {v}' for k, v in raw.items()) + "}"
    return client.request(method, path, content=text, headers={**headers, "Content-Type": "application/json"})


@pytest.mark.parametrize("number", ["1e999", "NaN", "-Infinity", "1e308", "9" * 20, "-1"])
def test_no_number_can_break_the_screens(client, manager, staff, number):
    product = "/api/inventory/products/1"
    for who, method, path, body, field in [
        (staff, "POST", "/api/crm/customers", CUSTOMER, "estimated_value"),
        (staff, "PUT", "/api/crm/customers/1", {"notes": "x"}, "estimated_value"),
        (manager, "POST", "/api/supply-chain/orders", ORDER, "total_amount"),
        (manager, "POST", "/api/inventory/products", PRODUCT, "unit_price"),
        (manager, "POST", "/api/inventory/products", PRODUCT, "quantity"),
        (manager, "PUT", product, {"unit": "x"}, "unit_price"),
        (manager, "PUT", product, {"unit": "x"}, "reorder_threshold"),
    ]:
        r = _send_raw(client, method, path, who, body, **{field: number})
        assert r.status_code == 422, (path, field, r.text)
    stock = {"transaction_type": "stock_in", "reason": "Test"}
    assert _send_raw(client, "POST", f"{product}/stock", staff, stock, quantity=number).status_code in (400, 422)

    for path in ("/api/dashboard/summary", "/api/crm/customers", "/api/analytics", "/api/inventory/products", "/api/supply-chain/orders"):
        assert client.get(path, headers=manager).status_code == 200


def test_out_of_range_ids_and_limits_are_refused(client, manager):
    too_big = "9" * 30
    stock = {"transaction_type": "stock_in", "quantity": 1, "reason": "Test"}
    assert client.post(f"/api/inventory/products/{too_big}/stock", json=stock, headers=manager).status_code == 422
    assert client.get(f"/api/crm/customers/{too_big}/interactions", headers=manager).status_code == 422
    assert client.get(f"/api/inventory/transactions?product_id={too_big}", headers=manager).status_code == 422
    assert client.get("/api/inventory/transactions?limit=-1", headers=manager).status_code == 422
    assert _send_raw(client, "POST", "/api/inventory/products", manager, PRODUCT, supplier_id=too_big).status_code == 422


def test_names_and_dates_must_make_sense(client, manager):
    def save(path, body):
        return client.post(path, json=body, headers=manager)

    for bad in ("banana", "2026-02-30", "0026-01-01", ""):
        assert save("/api/crm/customers", {**CUSTOMER, "follow_up_date": bad}).status_code == 422
        assert save("/api/supply-chain/orders", {**ORDER, "expected_delivery_date": bad}).status_code == 422
        move = client.patch("/api/supply-chain/orders/1/status", json={"status": "placed", "expected_delivery_date": bad or "x"}, headers=manager)
        assert move.status_code == 422
    employee = {"employee_code": "EMP-T", "full_name": "Test Person", "email": "t@example.com", "department": "Quality", "designation": "Tester"}
    for path, body, field in [
        ("/api/crm/customers", CUSTOMER, "company_name"),
        ("/api/supply-chain/orders", ORDER, "title"),
        ("/api/inventory/products", PRODUCT, "category"),
        ("/api/employees", employee, "department"),
    ]:
        r = save(path, {**body, field: "   "})
        assert r.status_code == 422
        # The form shows this text, so it has to say which box is wrong
        assert r.json()["detail"][0]["msg"].startswith(field.replace("_", " ").capitalize())


def test_passwords_keep_their_spaces(client, admin):
    person = {**NEW_PERSON, "password": " spaced out "}
    client.post("/api/auth/register", json=person)
    client.patch(f"/api/users/{_find_account(client, admin, person['email'])['id']}", json={"is_active": True}, headers=admin)
    assert client.post("/api/auth/login", json={"email": person["email"], "password": "spaced out"}).status_code == 401
    _login(client, f"  {person['email'].upper()} ", person["password"])


def test_staff_can_only_record_attendance_as_it_happens(client, manager, staff):
    yesterday = (date.today() - timedelta(days=1)).isoformat()

    def act(who, **body):
        return client.post("/api/employees/attendance", json={"employee_id": 1, **body}, headers=who)

    absent = act(manager, action="correct", attendance_date=yesterday, status="absent", notes="Off sick")
    assert absent.status_code == 200
    for body in (
        {"action": "check_in", "attendance_date": yesterday},
        {"action": "check_in", "check_in": "08:00"},
        {"action": "check_out", "check_out": "17:00"},
        {"action": "correct", "status": "present"},
    ):
        assert act(staff, **body).status_code == 403
    # Changing another day is always a correction, so the correction log shows it
    assert act(manager, action="check_in", attendance_date=yesterday, check_in="08:00").status_code == 400

    import database
    with database.db_session() as conn:
        conn.execute("DELETE FROM attendance WHERE attendance_date = ?", (date.today().isoformat(),))
    assert act(staff, action="check_in").status_code == 200
    assert act(staff, action="check_out").status_code == 200


def test_attendance_dates_and_times_must_make_sense(client, manager):
    def correct(**body):
        body = {"employee_id": 1, "action": "correct", "status": "present", "notes": "Test", **body}
        return client.post("/api/employees/attendance", json=body, headers=manager)

    assert correct(attendance_date="banana").status_code == 422
    assert correct(attendance_date=(date.today() + timedelta(days=1)).isoformat()).status_code == 400
    for wrong_time in ("banana", "25:00", "8:30", "08:60"):
        assert correct(check_in=wrong_time).status_code == 422
    assert correct(check_in="19:54", check_out="19:31").status_code == 400
    assert correct(check_in="", check_out="17:00").status_code == 400

    day = correct(check_in="08:30", check_out="17:00").json()["attendance"]
    assert (day["check_in"], day["check_out"]) == ("08:30", "17:00")
    # Emptying a time clears it; leaving it out keeps it
    day = correct(check_out="").json()["attendance"]
    assert (day["check_in"], day["check_out"]) == ("08:30", None)


def test_staff_only_get_what_their_screens_show(client, manager, staff):
    for path in (
        "/api/analytics",
        "/api/ai/insights",
        "/api/reports/export/csv?report_type=customers",
        "/api/supply-chain/orders",
        "/api/supply-chain/suppliers",
    ):
        assert client.get(path, headers=staff).status_code == 403
        assert client.get(path, headers=manager).status_code == 200
    assert client.patch("/api/supply-chain/orders/1/status", json={"status": "delivered"}, headers=staff).status_code == 403
    # The Employees screen needs this one, and staff have that screen
    assert client.get("/api/employees/attendance/report", headers=staff).status_code == 200

    for_staff, for_manager = (client.get("/api/dashboard/summary", headers=h).json() for h in (staff, manager))
    assert set(for_manager["kpis"]) - set(for_staff["kpis"]) == {"inventory_value", "total_employees", "pending_orders", "delayed_shipments"}
    assert set(for_manager["charts"]) - set(for_staff["charts"]) == {"customer_pipeline", "order_status"}


def test_live_updates_need_a_session_and_stop_with_it(client, admin, staff):
    import main

    staff_path = f"/api/users/{_find_account(client, admin, 'staff@operix.io')['id']}"
    session = HTTPAuthorizationCredentials(scheme="Bearer", credentials=staff["Authorization"].split()[1])

    async def listen():
        stream = (await main.event_stream(session)).body_iterator
        assert "connected" in await anext(stream)
        await main.broadcaster.publish("customer_updated", {"customer_id": 1})
        assert "customer_updated" in await anext(stream)
        # Removing access ends the stream at once, and nothing more is sent on it
        assert client.patch(staff_path, json={"is_active": False}, headers=admin).status_code == 200
        await main.broadcaster.publish("notification_created", {"title": "Not for you"})
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(anext(stream), timeout=5)

    asyncio.run(listen())
    assert client.get("/api/events/stream").status_code == 401


def test_wrong_passwords_run_into_a_limit(client, monkeypatch, caplog):
    import limits
    import main

    email, password = "staff@operix.io", "OperixStaff!2026"

    def sign_in(with_password, who=client, as_email=email):
        return who.post("/api/auth/login", json={"email": as_email, "password": with_password})

    # Getting it right starts the count again
    for _ in range(2):
        assert [sign_in("wrong").status_code for _ in range(4)] == [401] * 4
        assert sign_in(password).status_code == 200

    assert [sign_in("wrong").status_code for _ in range(5)] == [401] * 5
    blocked = sign_in(password)
    assert blocked.status_code == 429
    assert "15 minutes" in blocked.json()["detail"]

    # It only stops the one who guessed: not other accounts, and not the owner on another computer
    assert sign_in("OperixManager!2026", as_email="manager@operix.io").status_code == 200
    assert sign_in(password, who=TestClient(main.app, client=("203.0.113.200", 1))).status_code == 200

    # A new password ends the wait, and so does time
    client.post("/api/auth/forgot-password", json={"email": email})
    reset = {"token": caplog.messages[-1].split()[-1], "new_password": "a-new-passphrase"}
    assert client.post("/api/auth/reset-password", json=reset).status_code == 200
    assert sign_in("a-new-passphrase").status_code == 200
    assert [sign_in("wrong").status_code for _ in range(6)][-1] == 429
    later = limits.now() + 15 * 60 + 1
    monkeypatch.setattr(limits, "now", lambda: later)
    assert sign_in("a-new-passphrase").status_code == 200


def test_guesses_are_limited_across_addresses_and_accounts(client):
    import main

    def guess(address, email):
        visitor = TestClient(main.app, client=(address, 1))
        return visitor.post("/api/auth/login", json={"email": email, "password": "wrong"}).status_code

    many_addresses = [guess(f"203.0.113.{n}", "staff@operix.io") for n in range(60)]
    many_accounts = [guess("198.51.100.1", f"p{n}@example.com") for n in range(60)]
    assert many_addresses[:20] == many_accounts[:20] == [401] * 20
    assert many_addresses[-1] == many_accounts[-1] == 429


def test_sign_in_checks_a_password_even_for_unknown_emails(client, monkeypatch):
    """Answering faster for unknown emails would reveal which ones have accounts."""
    import main

    checked = []
    monkeypatch.setattr(main, "verify_password", lambda password, stored: checked.append(stored) or False)
    client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong"})
    assert len(checked) == 1 and "$" in checked[0]


def test_csv_cells_cannot_run_as_formulas(client, manager, staff):
    tricky = {"company_name": '=HYPERLINK("http://example.com","Open")', "contact_name": "@SUM(A1)", "enquiry_topic": "-1+1", "estimated_value": 12.345}
    assert client.post("/api/crm/customers", json={**CUSTOMER, **tricky}, headers=staff).status_code == 201
    text = client.get("/api/reports/export/csv?report_type=customers", headers=manager).text
    rows = list(csv.DictReader(io.StringIO(text)))
    assert not [cell for row in rows for cell in row.values() if cell.startswith(("=", "+", "-", "@"))]
    assert rows[-1]["Phone"] == "'+33-1-5550-0000"
    assert float(rows[-1]["Estimated Value (USD)"]) == pytest.approx(12.35, abs=0.011)


def test_only_known_reports_can_be_exported(client, manager):
    for report_type in ("inventory", "customers", "orders", "attendance"):
        assert client.get("/api/reports/export/csv", params={"report_type": report_type}, headers=manager).status_code == 200
    for report_type in ("nonsense", "é"):
        assert client.get("/api/reports/export/csv", params={"report_type": report_type}, headers=manager).status_code == 422


def test_people_cannot_act_under_someone_elses_name(client, admin, staff):
    def rename(name):
        return client.patch("/api/auth/profile", json={"full_name": name}, headers=staff)

    assert rename(" elena  vance ").status_code == 400
    before = _activity(client, admin)
    assert rename("Priya Nair").status_code == 200  # saved without a change
    assert _activity(client, admin) == before
    assert rename("Priya N.").json()["user"]["full_name"] == "Priya N."
    newest = _activity(client, admin)[0]
    assert "Priya Nair" in newest["details"] and "Priya N." in newest["details"]


def test_a_new_follow_up_date_closes_the_alert(client, manager, staff):
    next_week = (date.today() + timedelta(days=7)).isoformat()

    def customer():
        items = client.get("/api/crm/customers", headers=staff).json()["items"]
        return next(c for c in items if c["company_name"] == "Meridian Cold Chain Logistics")

    def alerts():
        return [n["title"] for n in client.get("/api/notifications", headers=staff).json()["items"]]

    late = customer()
    path = f"/api/crm/customers/{late['id']}/interactions"
    talk = {"interaction_type": "call", "summary": "Left a message"}
    assert late["is_overdue"] == 1
    assert "follow-up date" in _insight(client, manager, "insight-crm-followup")["ai_recommendation"]

    assert client.post(path, json=talk, headers=staff).status_code == 201
    assert customer()["follow_up_date"] == late["follow_up_date"]
    assert f"Overdue Follow-up: {late['company_name']}" in alerts()

    r = client.post(path, json={**talk, "next_follow_up_date": next_week}, headers=staff)
    assert r.status_code == 201
    assert r.json()["customer"]["follow_up_date"] == next_week
    assert (customer()["follow_up_date"], customer()["is_overdue"]) == (next_week, 0)
    assert f"Overdue Follow-up: {late['company_name']}" not in alerts()


def test_a_late_order_can_get_a_new_delivery_date(client, manager):
    late = next(o for o in client.get("/api/supply-chain/orders", headers=manager).json()["items"] if o["order_number"] == "PO-2026-8841")
    next_week = (date.today() + timedelta(days=7)).isoformat()
    change = {"status": "in_transit", "expected_delivery_date": next_week}
    order = client.patch(f"/api/supply-chain/orders/{late['id']}/status", json=change, headers=manager).json()["order"]
    assert (order["status"], order["expected_delivery_date"]) == ("in_transit", next_week)
    titles = [n["title"] for n in client.get("/api/notifications", headers=manager).json()["items"]]
    assert "Delayed Shipment: PO-2026-8841" not in titles
    assert next_week in _activity(client, manager)[0]["details"]


def test_a_new_delivery_date_leaves_the_status_alone(client, manager):
    before = next(o for o in client.get("/api/supply-chain/orders", headers=manager).json()["items"] if o["status"] == "in_transit")
    next_month = (date.today() + timedelta(days=30)).isoformat()
    path = f"/api/supply-chain/orders/{before['id']}/status"
    after = client.patch(path, json={"expected_delivery_date": next_month}, headers=manager).json()["order"]
    assert (after["status"], after["expected_delivery_date"]) == ("in_transit", next_month)


def test_attendance_cannot_pass_100_percent(client, manager):
    people = client.get("/api/employees", headers=manager).json()["items"]
    assert "on_leave" in [p["status"] for p in people]  # someone on leave can still turn up
    for p in people:
        everyone_in = {"employee_id": p["id"], "action": "correct", "status": "present", "notes": "All in"}
        assert client.post("/api/employees/attendance", json=everyone_in, headers=manager).status_code == 200
    kpis = client.get("/api/dashboard/summary", headers=manager).json()["kpis"]
    assert kpis["present_today"] == kpis["total_employees"] == len(people)
    assert "100.0%" in _insight(client, manager, "insight-hr-attendance")["title"]


def test_half_days_are_in_the_attendance_chart(client, manager):
    half = {"employee_id": 1, "action": "correct", "status": "half_day", "notes": "Left at noon"}
    client.post("/api/employees/attendance", json=half, headers=manager)
    chart = client.get("/api/dashboard/summary", headers=manager).json()["charts"]["employee_attendance"]
    assert next(day for day in chart if day["day"] == date.today().isoformat())["half_day"] == 1


def test_stock_chart_uses_the_local_day(client, manager, monkeypatch):
    import database

    monkeypatch.setenv("TZ", "Asia/Kolkata")
    time.tzset()
    try:
        day = date.today() - timedelta(days=2)
        # 02:00 in India is still the evening before in UTC, which is how times are stored
        moved_at = datetime(day.year, day.month, day.day, 2).astimezone(timezone.utc).isoformat()
        assert moved_at[:10] < day.isoformat()
        with database.db_session() as conn:
            conn.execute("DELETE FROM inventory_transactions")
            conn.execute(
                """
                INSERT INTO inventory_transactions (
                    business_id, product_id, transaction_type, quantity_delta, previous_quantity, new_quantity, reason, created_at
                ) SELECT business_id, id, 'stock_in', 5, quantity, quantity + 5, 'Night shift', ? FROM products LIMIT 1
                """,
                (moved_at,),
            )

        def chart(days):
            summary = client.get(f"/api/dashboard/summary?days={days}", headers=manager).json()
            return [row["day"] for row in summary["charts"]["inventory_movement"]]

        assert chart(14) == chart(3) == [day.isoformat()]
        assert chart(2) == []  # today and yesterday
    finally:
        monkeypatch.undo()
        time.tzset()


def test_search_knows_all_letters_and_takes_symbols_literally(client, manager):
    client.post("/api/crm/customers", json=CUSTOMER, headers=manager)
    client.post("/api/inventory/products", json={**PRODUCT, "name": "Écrou"}, headers=manager)

    def found(path, text, key):
        return [i[key] for i in client.get(path, params={"search": text}, headers=manager).json()["items"]]

    for text in ("Émile", "émile", "ÉMILE", "E\u0301mile", " émile "):
        assert found("/api/crm/customers", text, "company_name") == ["Émile & Fils"]
    assert found("/api/inventory/products", "écrou", "name") == ["Écrou"]
    for symbol in ("%", "_"):
        assert found("/api/crm/customers", symbol, "company_name") == found("/api/inventory/products", symbol, "name") == []

    def counted(text):
        return client.get("/api/dashboard/summary", params={"search": text}, headers=manager).json()["kpis"]["total_products"]

    assert (counted("écrou"), counted("%")) == (1, 0)


def test_product_edits_are_checked_like_new_products(client, manager):
    first, second = client.get("/api/inventory/products", headers=manager).json()["items"][:2]

    def edit(**change):
        return client.put(f"/api/inventory/products/{first['id']}", json=change, headers=manager)

    assert "already exists" in edit(sku=second["sku"].lower()).json()["detail"]
    assert edit(supplier_id=999).status_code == 400
    assert edit(name="   ").status_code == 422
    saved = edit(name="  Renamed part ", sku=" new-1 ").json()["product"]
    assert (saved["name"], saved["sku"]) == ("Renamed part", "NEW-1")
    assert edit(sku="new-1").status_code == 200  # its own code isn't a duplicate

    assert client.post("/api/inventory/products", json={**PRODUCT, "supplier_id": 999}, headers=manager).status_code == 400
    assert client.post("/api/supply-chain/orders", json={**ORDER, "supplier_id": 999}, headers=manager).status_code == 400


def test_analytics_offers_every_category_and_department(client, manager):
    employee = {"employee_code": "EMP-T", "full_name": "Test Person", "email": "t@example.com", "department": "Night Shift", "designation": "Tester"}
    assert client.post("/api/employees", json=employee, headers=manager).status_code == 201
    assert client.post("/api/inventory/products", json=PRODUCT, headers=manager).status_code == 201
    # Also while a filter is on, or there would be no way to pick another one
    data = client.get("/api/analytics?category=Testing&department=Quality", headers=manager).json()
    assert {"Testing", "Machining"} <= set(data["categories"])
    assert {"Night Shift", "Quality"} <= set(data["departments"])


def test_a_page_that_missed_updates_is_disconnected(client, staff):
    """It reconnects by itself and loads everything again. Left connected, it would look live and stay out of date."""
    import main

    session = HTTPAuthorizationCredentials(scheme="Bearer", credentials=staff["Authorization"].split()[1])

    async def fall_behind():
        stream = (await main.event_stream(session)).body_iterator
        assert "connected" in await anext(stream)
        for n in range(150):
            await main.broadcaster.publish("inventory_updated", {"product_id": n})
        for _ in range(151):
            await asyncio.wait_for(anext(stream), timeout=2)

    with pytest.raises(StopAsyncIteration):
        asyncio.run(fall_behind())


def test_every_new_alert_is_announced(client, manager, monkeypatch):
    import main

    sent = []

    async def publish(event_type, payload):
        sent.append(event_type)

    monkeypatch.setattr(main.broadcaster, "publish", publish)
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    low = client.post("/api/inventory/products", json={**PRODUCT, "reorder_threshold": 5}, headers=manager).json()["product"]
    enough = client.post("/api/inventory/products", json={**PRODUCT, "sku": "TEST-2"}, headers=manager).json()["product"]
    assert low["id"] != enough["id"]
    client.put(f"/api/inventory/products/{enough['id']}", json={"reorder_threshold": 5}, headers=manager)
    client.put("/api/crm/customers/1", json={"status": "lead", "follow_up_date": yesterday}, headers=manager)
    assert sent == [
        "inventory_updated", "notification_created",
        "inventory_updated",
        "inventory_updated", "notification_created",
        "customer_updated", "notification_created",
    ]


VERCEL_CHECK = """
import time
from fastapi.testclient import TestClient
import database, main, seed

ACCOUNT = {"email": "staff@operix.io", "password": "OperixStaff!2026"}
VISITOR = {"x-real-ip": "203.0.113.7"}

assert str(database.DEFAULT_DB_PATH) == "/tmp/operix.db"
assert time.strftime("%z") == "+0530"
with TestClient(main.app) as client:
    session = {"Authorization": "Bearer " + client.post("/api/auth/login", json=ACCOUNT).json()["access_token"]}
    # What a restart on Vercel does: the database is gone and gets made again.
    database.DB_PATH = database.DB_PATH.with_name("after-restart.db")
    seed.seed_database()
    assert client.get("/api/auth/me", headers=session).status_code == 200
    # One visitor's wrong passwords must not make the others wait.
    wrong = {**ACCOUNT, "password": "wrong-password"}
    assert [client.post("/api/auth/login", json=wrong, headers=VISITOR).status_code for _ in range(6)] == [401] * 5 + [429]
    assert client.post("/api/auth/login", json=ACCOUNT, headers={"x-real-ip": "203.0.113.8"}).status_code == 200
"""


def test_demo_on_vercel(tmp_path):
    # In a process of its own, because the time zone applies to the whole process.
    env = {**os.environ, "VERCEL": "1", "OPERIX_DB_PATH": str(tmp_path / "vercel.db"), "PYTHONPATH": str(BACKEND_DIR)}
    result = subprocess.run([sys.executable, "-c", VERCEL_CHECK], env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr[-2000:]
