from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from auth import get_current_user, require_roles
from database import db_session
from schemas import (
    MAX_NUMBER,
    AttendanceActionRequest,
    CustomerCreate,
    CustomerUpdate,
    Day,
    EmployeeCreate,
    InteractionCreate,
    OrderCreate,
    OrderStatusUpdate,
    ProductCreate,
    ProductUpdate,
    RecordId,
    StockOperationRequest,
    SupplierCreate,
)
from services import (
    broadcaster,
    log_activity,
    sync_customer_alert,
    sync_order_alert,
    sync_product_alert,
    utc_now_iso,
)

router = APIRouter(prefix="/api")


def check_supplier(conn, business_id: int, supplier_id: Optional[int]) -> None:
    if supplier_id is not None and not conn.execute(
        "SELECT 1 FROM suppliers WHERE id = ? AND business_id = ?", (supplier_id, business_id)
    ).fetchone():
        raise HTTPException(status_code=400, detail="Supplier not found.")


def check_sku_is_free(conn, business_id: int, sku: str, product_id: Optional[int] = None) -> None:
    if conn.execute(
        "SELECT 1 FROM products WHERE business_id = ? AND sku = ? AND id IS NOT ?", (business_id, sku, product_id)
    ).fetchone():
        raise HTTPException(status_code=400, detail=f"SKU '{sku}' already exists.")


# ---------------------------------------------------------------------------
# INVENTORY MANAGEMENT
# ---------------------------------------------------------------------------
@router.get("/inventory/products")
def list_products(
    search: str = Query(default=""),
    category: str = Query(default=""),
    low_stock_only: bool = Query(default=False),
    user: dict = Depends(get_current_user),
):
    query = """
        SELECT p.*, s.name AS supplier_name, s.email AS supplier_email
        FROM products p
        LEFT JOIN suppliers s ON s.id = p.supplier_id
        WHERE p.business_id = ?
    """
    params: list = [user["business_id"]]
    if search:
        query += " AND contains(?, p.name, p.sku, p.category)"
        params.append(search)
    if category and category != "All":
        query += " AND p.category = ?"
        params.append(category)
    if low_stock_only:
        query += " AND p.quantity < p.reorder_threshold"
    query += " ORDER BY p.updated_at DESC, p.id DESC"

    with db_session() as conn:
        rows = conn.execute(query, params).fetchall()
        categories = [
            r["category"]
            for r in conn.execute(
                "SELECT DISTINCT category FROM products WHERE business_id = ? ORDER BY category",
                (user["business_id"],),
            ).fetchall()
        ]
    return {"items": [dict(r) for r in rows], "categories": categories}


@router.post("/inventory/products", status_code=status.HTTP_201_CREATED)
async def create_product(
    body: ProductCreate,
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    now = utc_now_iso()
    sku = body.sku.upper()
    with db_session() as conn:
        check_sku_is_free(conn, user["business_id"], sku)
        check_supplier(conn, user["business_id"], body.supplier_id)
        cur = conn.execute(
            """
            INSERT INTO products (
                business_id, supplier_id, name, sku, category, quantity, unit_price,
                reorder_threshold, unit, location, updated_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["business_id"],
                body.supplier_id,
                body.name,
                sku,
                body.category,
                body.quantity,
                body.unit_price,
                body.reorder_threshold,
                body.unit,
                body.location,
                now,
                now,
            ),
        )
        product_id = cur.lastrowid
        if body.quantity > 0:
            conn.execute(
                """
                INSERT INTO inventory_transactions (
                    business_id, product_id, transaction_type, quantity_delta,
                    previous_quantity, new_quantity, reason, performed_by, created_at
                ) VALUES (?, ?, 'stock_in', ?, 0, ?, 'Initial product registration', ?, ?)
                """,
                (user["business_id"], product_id, body.quantity, body.quantity, user["id"], now),
            )
        product_row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        new_alert = sync_product_alert(conn, user["business_id"], product_row)
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "PRODUCT_CREATED",
            "product",
            product_id,
            f"Added product {product_row['name']} ({product_row['sku']}) with qty {product_row['quantity']}.",
        )

    await broadcaster.publish("inventory_updated", {"product_id": product_id, "alert_created": bool(new_alert)})
    if new_alert:
        await broadcaster.publish("notification_created", new_alert)
    return {"product": dict(product_row), "alert": new_alert}


@router.put("/inventory/products/{product_id}")
async def update_product(
    product_id: RecordId,
    body: ProductUpdate,
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    with db_session() as conn:
        existing = conn.execute(
            "SELECT * FROM products WHERE id = ? AND business_id = ?",
            (product_id, user["business_id"]),
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Product not found.")

        # supplier_id is the one field that may be set to null: that is how the form says "No Supplier".
        updates = {
            k: v
            for k, v in body.model_dump(exclude_unset=True).items()
            if v is not None or k == "supplier_id"
        }
        if not updates:
            return {"product": dict(existing)}
        if "sku" in updates:
            updates["sku"] = updates["sku"].upper()
            check_sku_is_free(conn, user["business_id"], updates["sku"], product_id)
        check_supplier(conn, user["business_id"], updates.get("supplier_id"))

        updates["updated_at"] = utc_now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE products SET {set_clause} WHERE id = ?", [*updates.values(), product_id])
        updated = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        new_alert = sync_product_alert(conn, user["business_id"], updated)
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "PRODUCT_UPDATED",
            "product",
            product_id,
            f"Updated metadata for {updated['name']} ({updated['sku']}).",
        )

    await broadcaster.publish("inventory_updated", {"product_id": product_id, "alert_created": bool(new_alert)})
    if new_alert:
        await broadcaster.publish("notification_created", new_alert)
    return {"product": dict(updated), "alert": new_alert}


@router.delete("/inventory/products/{product_id}")
async def delete_product(
    product_id: RecordId,
    user: dict = Depends(require_roles(["administrator"])),
):
    with db_session() as conn:
        existing = conn.execute(
            "SELECT * FROM products WHERE id = ? AND business_id = ?",
            (product_id, user["business_id"]),
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Product not found.")
        conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.execute(
            "UPDATE notifications SET is_resolved = 1 WHERE business_id = ? AND dedup_key = ?",
            (user["business_id"], f"low_stock:product:{product_id}"),
        )
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "PRODUCT_DELETED",
            "product",
            product_id,
            f"Deleted product {existing['name']} ({existing['sku']}).",
        )

    await broadcaster.publish("inventory_updated", {"product_id": product_id, "deleted": True})
    return {"deleted": True, "product_id": product_id}


@router.post("/inventory/products/{product_id}/stock")
async def record_stock_operation(
    product_id: RecordId,
    body: StockOperationRequest,
    user: dict = Depends(get_current_user),
):
    if body.transaction_type == "adjustment" and user["role"] not in ("administrator", "manager"):
        raise HTTPException(status_code=403, detail="Only administrators or managers can perform stock adjustments.")

    now = utc_now_iso()
    with db_session() as conn:
        product = conn.execute(
            "SELECT * FROM products WHERE id = ? AND business_id = ?",
            (product_id, user["business_id"]),
        ).fetchone()
        if not product:
            raise HTTPException(status_code=404, detail="Product not found.")

        prev_qty = product["quantity"]
        if body.transaction_type == "stock_in":
            if body.quantity <= 0:
                raise HTTPException(status_code=400, detail="Stock-in quantity must be positive.")
            delta = body.quantity
            new_qty = prev_qty + delta
        elif body.transaction_type == "stock_out":
            if body.quantity <= 0:
                raise HTTPException(status_code=400, detail="Stock-out quantity must be positive.")
            if body.quantity > prev_qty:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock. Available: {prev_qty} {product['unit']}, requested out: {body.quantity}.",
                )
            delta = -body.quantity
            new_qty = prev_qty + delta
        else:  # adjustment sets new absolute quantity
            new_qty = body.quantity
            delta = new_qty - prev_qty
        if new_qty > MAX_NUMBER:
            raise HTTPException(
                status_code=400, detail=f"Stock can't be more than {MAX_NUMBER:,}. Available now: {prev_qty:,}."
            )

        conn.execute(
            "UPDATE products SET quantity = ?, updated_at = ? WHERE id = ?",
            (new_qty, now, product_id),
        )
        conn.execute(
            """
            INSERT INTO inventory_transactions (
                business_id, product_id, transaction_type, quantity_delta,
                previous_quantity, new_quantity, reason, performed_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["business_id"],
                product_id,
                body.transaction_type,
                delta,
                prev_qty,
                new_qty,
                body.reason,
                user["id"],
                now,
            ),
        )
        updated_product = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        new_alert = sync_product_alert(conn, user["business_id"], updated_product)
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            body.transaction_type.upper(),
            "product",
            product_id,
            f"{body.transaction_type} ({delta:+d}) on {updated_product['name']} [{prev_qty} -> {new_qty}]. Reason: {body.reason}",
        )

    await broadcaster.publish(
        "inventory_updated",
        {
            "product_id": product_id,
            "new_quantity": new_qty,
            "alert_created": bool(new_alert),
        },
    )
    if new_alert:
        await broadcaster.publish("notification_created", new_alert)

    return {"product": dict(updated_product), "alert": new_alert}


@router.get("/inventory/transactions")
def list_inventory_transactions(
    product_id: Optional[RecordId] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    user: dict = Depends(get_current_user),
):
    query = """
        SELECT t.*, p.name AS product_name, p.sku, u.full_name AS actor_name
        FROM inventory_transactions t
        JOIN products p ON p.id = t.product_id
        LEFT JOIN users u ON u.id = t.performed_by
        WHERE t.business_id = ?
    """
    params: list = [user["business_id"]]
    if product_id is not None:
        query += " AND t.product_id = ?"
        params.append(product_id)
    query += " ORDER BY t.created_at DESC, t.id DESC LIMIT ?"
    params.append(limit)
    with db_session() as conn:
        rows = conn.execute(query, params).fetchall()
    return {"items": [dict(r) for r in rows]}


# ---------------------------------------------------------------------------
# CUSTOMER RELATIONSHIP MANAGEMENT (CRM)
# ---------------------------------------------------------------------------
@router.get("/crm/customers")
def list_customers(
    search: str = Query(default=""),
    status_filter: str = Query(default=""),
    overdue_only: bool = Query(default=False),
    user: dict = Depends(get_current_user),
):
    today_str = date.today().isoformat()
    query = """
        SELECT c.*, u.full_name AS assigned_name,
               CASE WHEN c.status IN ('lead', 'prospect', 'at_risk') AND c.follow_up_date < ? THEN 1 ELSE 0 END AS is_overdue
        FROM customers c
        LEFT JOIN users u ON u.id = c.assigned_to
        WHERE c.business_id = ?
    """
    params: list = [today_str, user["business_id"]]
    if search:
        query += " AND contains(?, c.company_name, c.contact_name, c.enquiry_topic)"
        params.append(search)
    if status_filter and status_filter != "All":
        query += " AND c.status = ?"
        params.append(status_filter)
    if overdue_only:
        query += " AND c.status IN ('lead', 'prospect', 'at_risk') AND c.follow_up_date < ?"
        params.append(today_str)
    query += " ORDER BY is_overdue DESC, c.follow_up_date ASC"

    with db_session() as conn:
        rows = conn.execute(query, params).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/crm/customers", status_code=status.HTTP_201_CREATED)
async def create_customer(body: CustomerCreate, user: dict = Depends(get_current_user)):
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO customers (
                business_id, company_name, contact_name, email, phone, status,
                enquiry_topic, follow_up_date, estimated_value, assigned_to, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["business_id"],
                body.company_name,
                body.contact_name,
                body.email,
                body.phone,
                body.status,
                body.enquiry_topic,
                body.follow_up_date,
                body.estimated_value,
                user["id"],
                body.notes,
                now,
                now,
            ),
        )
        cid = cur.lastrowid
        row = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        new_alert = sync_customer_alert(conn, user["business_id"], row)
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "CUSTOMER_CREATED",
            "customer",
            cid,
            f"Added CRM record for {body.company_name} ({body.status}).",
        )
    await broadcaster.publish("customer_updated", {"customer_id": cid})
    if new_alert:
        await broadcaster.publish("notification_created", new_alert)
    return {"customer": dict(row), "alert": new_alert}


@router.put("/crm/customers/{customer_id}")
async def update_customer(customer_id: RecordId, body: CustomerUpdate, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        existing = conn.execute(
            "SELECT * FROM customers WHERE id = ? AND business_id = ?",
            (customer_id, user["business_id"]),
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Customer not found.")
        updates = {k: v for k, v in body.model_dump().items() if v is not None}
        if updates:
            updates["updated_at"] = utc_now_iso()
            set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
            conn.execute(f"UPDATE customers SET {set_clause} WHERE id = ?", [*updates.values(), customer_id])
        updated = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
        new_alert = sync_customer_alert(conn, user["business_id"], updated)
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "CUSTOMER_UPDATED",
            "customer",
            customer_id,
            f"Updated CRM profile for {updated['company_name']}.",
        )
    await broadcaster.publish("customer_updated", {"customer_id": customer_id})
    if new_alert:
        await broadcaster.publish("notification_created", new_alert)
    return {"customer": dict(updated), "alert": new_alert}


@router.get("/crm/customers/{customer_id}/interactions")
def list_customer_interactions(customer_id: RecordId, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT i.*, u.full_name AS actor_name
            FROM customer_interactions i
            LEFT JOIN users u ON u.id = i.created_by
            WHERE i.business_id = ? AND i.customer_id = ?
            ORDER BY i.created_at DESC
            """,
            (user["business_id"], customer_id),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/crm/customers/{customer_id}/interactions", status_code=status.HTTP_201_CREATED)
async def add_customer_interaction(
    customer_id: RecordId,
    body: InteractionCreate,
    user: dict = Depends(get_current_user),
):
    now = utc_now_iso()
    with db_session() as conn:
        cust = conn.execute(
            "SELECT * FROM customers WHERE id = ? AND business_id = ?",
            (customer_id, user["business_id"]),
        ).fetchone()
        if not cust:
            raise HTTPException(status_code=404, detail="Customer not found.")
        cur = conn.execute(
            """
            INSERT INTO customer_interactions (
                business_id, customer_id, interaction_type, summary, outcome, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (user["business_id"], customer_id, body.interaction_type, body.summary, body.outcome, user["id"], now),
        )
        new_alert = None
        details = f"Logged {body.interaction_type} with {cust['company_name']}: {body.summary}"
        if body.next_follow_up_date:
            conn.execute(
                "UPDATE customers SET follow_up_date = ?, updated_at = ? WHERE id = ?",
                (body.next_follow_up_date, now, customer_id),
            )
            cust = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
            new_alert = sync_customer_alert(conn, user["business_id"], cust)
            details += f" (next follow-up: {body.next_follow_up_date})"
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "CRM_INTERACTION",
            "customer",
            customer_id,
            details,
        )
        row = conn.execute("SELECT * FROM customer_interactions WHERE id = ?", (cur.lastrowid,)).fetchone()
    await broadcaster.publish("customer_updated", {"customer_id": customer_id})
    if new_alert:
        await broadcaster.publish("notification_created", new_alert)
    return {"interaction": dict(row), "customer": dict(cust), "alert": new_alert}


# ---------------------------------------------------------------------------
# EMPLOYEE & ATTENDANCE MANAGEMENT
# ---------------------------------------------------------------------------
@router.get("/employees")
def list_employees(
    department: str = Query(default=""),
    attendance_date: Optional[Day] = Query(default=None),
    user: dict = Depends(get_current_user),
):
    target_date = attendance_date or date.today().isoformat()
    query = """
        SELECT e.*,
               a.id AS attendance_id,
               a.status AS today_status,
               a.check_in,
               a.check_out,
               a.notes AS attendance_notes,
               a.corrected_by
        FROM employees e
        LEFT JOIN attendance a ON a.employee_id = e.id AND a.attendance_date = ?
        WHERE e.business_id = ?
    """
    params: list = [target_date, user["business_id"]]
    if department and department != "All":
        query += " AND e.department = ?"
        params.append(department)
    query += " ORDER BY e.employee_code ASC"

    with db_session() as conn:
        rows = conn.execute(query, params).fetchall()
        depts = [
            r["department"]
            for r in conn.execute(
                "SELECT DISTINCT department FROM employees WHERE business_id = ? ORDER BY department",
                (user["business_id"],),
            ).fetchall()
        ]
    return {"items": [dict(r) for r in rows], "departments": depts, "attendance_date": target_date}


@router.post("/employees", status_code=status.HTTP_201_CREATED)
async def create_employee(
    body: EmployeeCreate,
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    now = utc_now_iso()
    employee_code = body.employee_code.upper()
    with db_session() as conn:
        dup = conn.execute("SELECT id FROM employees WHERE employee_code = ?", (employee_code,)).fetchone()
        if dup:
            raise HTTPException(status_code=400, detail=f"Employee ID '{employee_code}' already exists.")
        cur = conn.execute(
            """
            INSERT INTO employees (
                business_id, employee_code, full_name, email, department, designation, status, joined_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["business_id"],
                employee_code,
                body.full_name,
                body.email,
                body.department,
                body.designation,
                body.status,
                date.today().isoformat(),
                now,
            ),
        )
        eid = cur.lastrowid
        row = conn.execute("SELECT * FROM employees WHERE id = ?", (eid,)).fetchone()
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "EMPLOYEE_REGISTERED",
            "employee",
            eid,
            f"Registered employee {body.full_name} ({employee_code}) in {body.department}.",
        )
    await broadcaster.publish("attendance_updated", {"employee_id": eid})
    return {"employee": dict(row)}


@router.post("/employees/attendance")
async def record_attendance(body: AttendanceActionRequest, user: dict = Depends(get_current_user)):
    today_str = date.today().isoformat()
    target_date = body.attendance_date or today_str
    now_time = datetime.now().strftime("%H:%M")
    now_iso = utc_now_iso()

    if user["role"] not in ("administrator", "manager"):
        if body.action == "correct":
            raise HTTPException(status_code=403, detail="Only administrators or managers can correct attendance records.")
        if target_date != today_str or body.check_in or body.check_out:
            raise HTTPException(status_code=403, detail="Only administrators or managers can choose the date or time.")
    if target_date > today_str:
        raise HTTPException(status_code=400, detail="Attendance can't be recorded for a day that hasn't come yet.")
    if target_date != today_str and body.action != "correct":
        raise HTTPException(status_code=400, detail="Another day can only be changed with a correction, so that it is logged as one.")

    with db_session() as conn:
        emp = conn.execute(
            "SELECT * FROM employees WHERE id = ? AND business_id = ?",
            (body.employee_id, user["business_id"]),
        ).fetchone()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found.")

        existing = conn.execute(
            "SELECT * FROM attendance WHERE employee_id = ? AND attendance_date = ?",
            (body.employee_id, target_date),
        ).fetchone()

        if body.action == "check_in":
            if existing and existing["check_in"]:
                raise HTTPException(
                    status_code=400,
                    detail=f"{emp['full_name']} already checked in at {existing['check_in']}. A manager can correct the record if that is wrong.",
                )
            cin = body.check_in or now_time
            st = "late" if cin > "09:15" else "present"
            if existing:
                conn.execute(
                    "UPDATE attendance SET status = ?, check_in = ?, notes = ?, updated_at = ? WHERE id = ?",
                    (st, cin, body.notes or existing["notes"], now_iso, existing["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO attendance (
                        business_id, employee_id, attendance_date, status, check_in, check_out, notes, corrected_by, updated_at
                    ) VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, ?)
                    """,
                    (user["business_id"], body.employee_id, target_date, st, cin, body.notes, now_iso),
                )
            log_activity(
                conn,
                user["business_id"],
                user["id"],
                user["full_name"],
                "ATTENDANCE_CHECK_IN",
                "employee",
                body.employee_id,
                f"Checked in {emp['full_name']} ({emp['employee_code']}) at {cin} ({st}).",
            )
        elif body.action == "check_out":
            cout = body.check_out or now_time
            if not existing or not existing["check_in"]:
                raise HTTPException(status_code=400, detail="Cannot check out before checking in for this date.")
            if cout < existing["check_in"]:
                raise HTTPException(
                    status_code=400,
                    detail=f"{emp['full_name']} checked in at {existing['check_in']}, so the check-out can't be at {cout}. A manager can correct the record.",
                )
            conn.execute(
                "UPDATE attendance SET check_out = ?, updated_at = ? WHERE id = ?",
                (cout, now_iso, existing["id"]),
            )
            log_activity(
                conn,
                user["business_id"],
                user["id"],
                user["full_name"],
                "ATTENDANCE_CHECK_OUT",
                "employee",
                body.employee_id,
                f"Checked out {emp['full_name']} ({emp['employee_code']}) at {cout}.",
            )
        else:  # correct
            new_status = body.status or (existing["status"] if existing else "present")
            cin = body.check_in if body.check_in is not None else (existing["check_in"] if existing else None)
            cout = body.check_out if body.check_out is not None else (existing["check_out"] if existing else None)
            if new_status == "absent":
                cin = cout = None
            cin, cout = cin or None, cout or None  # an emptied time clears what was recorded
            if cout and not cin:
                raise HTTPException(status_code=400, detail="A check-out time needs a check-in time.")
            if cout and cout < cin:
                raise HTTPException(status_code=400, detail="The check-out time can't be before the check-in time.")
            if existing:
                conn.execute(
                    """
                    UPDATE attendance
                    SET status = ?, check_in = ?, check_out = ?, notes = ?, corrected_by = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (new_status, cin, cout, body.notes, user["id"], now_iso, existing["id"]),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO attendance (
                        business_id, employee_id, attendance_date, status, check_in, check_out, notes, corrected_by, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (user["business_id"], body.employee_id, target_date, new_status, cin, cout, body.notes, user["id"], now_iso),
                )
            log_activity(
                conn,
                user["business_id"],
                user["id"],
                user["full_name"],
                "ATTENDANCE_CORRECTED",
                "employee",
                body.employee_id,
                f"Corrected attendance for {emp['full_name']} on {target_date} to '{new_status}'. Note: {body.notes or 'N/A'}",
            )

        updated = conn.execute(
            "SELECT * FROM attendance WHERE employee_id = ? AND attendance_date = ?",
            (body.employee_id, target_date),
        ).fetchone()

    await broadcaster.publish("attendance_updated", {"employee_id": body.employee_id, "date": target_date})
    return {"attendance": dict(updated)}


@router.get("/employees/attendance/report")
def attendance_report(
    attendance_date: Optional[Day] = Query(default=None),
    user: dict = Depends(get_current_user),
):
    target_date = attendance_date or date.today().isoformat()
    with db_session() as conn:
        summary_rows = conn.execute(
            """
            SELECT status, COUNT(*) AS cnt
            FROM attendance
            WHERE business_id = ? AND attendance_date = ?
            GROUP BY status
            """,
            (user["business_id"], target_date),
        ).fetchall()
        corrections = conn.execute(
            """
            SELECT l.*
            FROM activity_logs l
            WHERE l.business_id = ? AND l.action = 'ATTENDANCE_CORRECTED'
            ORDER BY l.created_at DESC LIMIT 20
            """,
            (user["business_id"],),
        ).fetchall()
    return {
        "date": target_date,
        "summary": {r["status"]: r["cnt"] for r in summary_rows},
        "correction_logs": [dict(r) for r in corrections],
    }


# ---------------------------------------------------------------------------
# SUPPLY CHAIN & SHIPMENT TRACKING
# ---------------------------------------------------------------------------
@router.get("/supply-chain/suppliers")
def list_suppliers(user: dict = Depends(require_roles(["administrator", "manager"]))):
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM suppliers WHERE business_id = ? ORDER BY rating DESC, name ASC",
            (user["business_id"],),
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/supply-chain/suppliers", status_code=status.HTTP_201_CREATED)
async def create_supplier(
    body: SupplierCreate,
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    now = utc_now_iso()
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO suppliers (
                business_id, name, contact_name, email, phone, country, lead_time_days, rating, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["business_id"],
                body.name,
                body.contact_name,
                body.email,
                body.phone,
                body.country,
                body.lead_time_days,
                body.rating,
                body.status,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM suppliers WHERE id = ?", (cur.lastrowid,)).fetchone()
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "SUPPLIER_CREATED",
            "supplier",
            cur.lastrowid,
            f"Registered supplier {body.name} ({body.country}).",
        )
    await broadcaster.publish("order_updated", {"supplier_id": cur.lastrowid})
    return {"supplier": dict(row)}


@router.get("/supply-chain/orders")
def list_orders(
    status_filter: str = Query(default=""),
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    query = """
        SELECT o.*, s.name AS supplier_name
        FROM orders o
        LEFT JOIN suppliers s ON s.id = o.supplier_id
        WHERE o.business_id = ?
    """
    params: list = [user["business_id"]]
    if status_filter and status_filter != "All":
        query += " AND o.status = ?"
        params.append(status_filter)
    query += " ORDER BY o.expected_delivery_date ASC, o.id DESC"

    with db_session() as conn:
        rows = conn.execute(query, params).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/supply-chain/orders", status_code=status.HTTP_201_CREATED)
async def create_order(
    body: OrderCreate,
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    now = utc_now_iso()
    today_str = date.today().isoformat()
    initial_status = "delayed" if body.expected_delivery_date < today_str else "placed"
    order_number = body.order_number.upper()
    tracking = body.tracking_code or f"TRK-{order_number[-5:]}"
    with db_session() as conn:
        dup = conn.execute("SELECT id FROM orders WHERE order_number = ?", (order_number,)).fetchone()
        if dup:
            raise HTTPException(status_code=400, detail=f"Order number '{order_number}' already exists.")
        check_supplier(conn, user["business_id"], body.supplier_id)
        cur = conn.execute(
            """
            INSERT INTO orders (
                business_id, supplier_id, order_number, title, items_summary, total_amount,
                status, order_date, expected_delivery_date, actual_delivery_date,
                tracking_code, carrier, notes, updated_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)
            """,
            (
                user["business_id"],
                body.supplier_id,
                order_number,
                body.title,
                body.items_summary,
                body.total_amount,
                initial_status,
                today_str,
                body.expected_delivery_date,
                tracking,
                body.carrier,
                body.notes,
                now,
                now,
            ),
        )
        oid = cur.lastrowid
        order_row = conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
        new_alert = sync_order_alert(conn, user["business_id"], order_row)
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "ORDER_CREATED",
            "order",
            oid,
            f"Created purchase order {order_row['order_number']} ({order_row['title']}).",
        )
    await broadcaster.publish("order_updated", {"order_id": oid})
    if new_alert:
        await broadcaster.publish("notification_created", new_alert)
    return {"order": dict(order_row), "alert": new_alert}


@router.patch("/supply-chain/orders/{order_id}/status")
async def update_order_status(
    order_id: RecordId,
    body: OrderStatusUpdate,
    user: dict = Depends(require_roles(["administrator", "manager"])),
):
    now = utc_now_iso()
    with db_session() as conn:
        existing = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND business_id = ?",
            (order_id, user["business_id"]),
        ).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Order not found.")

        new_status = body.status or existing["status"]
        actual_deliv = date.today().isoformat() if body.status == "delivered" else existing["actual_delivery_date"]
        exp_date = body.expected_delivery_date or existing["expected_delivery_date"]
        notes = body.notes if body.notes is not None else existing["notes"]

        conn.execute(
            """
            UPDATE orders
            SET status = ?, expected_delivery_date = ?, actual_delivery_date = ?, notes = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_status, exp_date, actual_deliv, notes, now, order_id),
        )
        updated = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        new_alert = sync_order_alert(conn, user["business_id"], updated)
        # The sync puts a past-due order back to 'delayed', so report what was actually saved.
        updated = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        changes = [
            f"{label} from '{existing[field]}' to '{updated[field]}'"
            for field, label in (("status", "status"), ("expected_delivery_date", "expected delivery"))
            if existing[field] != updated[field]
        ]
        log_activity(
            conn,
            user["business_id"],
            user["id"],
            user["full_name"],
            "ORDER_STATUS_UPDATED",
            "order",
            order_id,
            f"Updated {updated['order_number']}: {' and '.join(changes) or 'nothing changed'}.",
        )
    await broadcaster.publish("order_updated", {"order_id": order_id, "status": updated["status"]})
    if new_alert:
        await broadcaster.publish("notification_created", new_alert)
    return {"order": dict(updated), "alert": new_alert}


# ---------------------------------------------------------------------------
# REAL-TIME NOTIFICATIONS
# ---------------------------------------------------------------------------
@router.get("/notifications")
def list_notifications(
    unread_only: bool = Query(default=False),
    include_resolved: bool = Query(default=False),
    user: dict = Depends(get_current_user),
):
    query = "SELECT * FROM notifications WHERE business_id = ?"
    params: list = [user["business_id"]]
    if unread_only:
        query += " AND is_read = 0"
    if not include_resolved:
        query += " AND is_resolved = 0"
    query += " ORDER BY is_read ASC, created_at DESC"
    with db_session() as conn:
        rows = conn.execute(query, params).fetchall()
        unread_cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM notifications WHERE business_id = ? AND is_read = 0 AND is_resolved = 0",
            (user["business_id"],),
        ).fetchone()["cnt"]
    return {"items": [dict(r) for r in rows], "unread_count": unread_cnt}


@router.patch("/notifications/{notification_id}/read")
async def mark_notification_read(notification_id: RecordId, user: dict = Depends(get_current_user)):
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM notifications WHERE id = ? AND business_id = ?",
            (notification_id, user["business_id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Notification not found.")
        conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notification_id,))
    await broadcaster.publish("notification_updated", {"id": notification_id, "is_read": True})
    return {"id": notification_id, "is_read": True}


@router.post("/notifications/read-all")
async def mark_all_notifications_read(user: dict = Depends(get_current_user)):
    with db_session() as conn:
        conn.execute(
            "UPDATE notifications SET is_read = 1 WHERE business_id = ? AND is_read = 0",
            (user["business_id"],),
        )
    await broadcaster.publish("notification_updated", {"all_read": True})
    return {"all_read": True}
