import asyncio
import json
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class EventBroadcaster:
    """In-memory pub/sub for Server-Sent Events (SSE) real-time updates."""

    def __init__(self) -> None:
        self._subscribers: List[asyncio.Queue] = []

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        if q in self._subscribers:
            self._subscribers.remove(q)

    async def publish(self, event_type: str, payload: Dict[str, Any]) -> None:
        message = json.dumps({"type": event_type, "payload": payload, "timestamp": utc_now_iso()})
        for q in list(self._subscribers):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                # This page is too far behind to get every update. None ends its stream (see event_stream);
                # the page then reconnects and loads everything again.
                self.unsubscribe(q)
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(None)


broadcaster = EventBroadcaster()


def log_activity(
    conn,
    business_id: int,
    user_id: Optional[int],
    actor_name: str,
    action: str,
    entity_type: str,
    entity_id: Optional[int],
    details: str,
    is_simulated: int = 0,
) -> None:
    conn.execute(
        """
        INSERT INTO activity_logs (
            business_id, user_id, actor_name, action, entity_type, entity_id, details, is_simulated, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (business_id, user_id, actor_name, action, entity_type, entity_id, details, is_simulated, utc_now_iso()),
    )


def upsert_unresolved_alert(
    conn,
    business_id: int,
    title: str,
    description: str,
    priority: str,
    category: str,
    related_entity_type: str,
    related_entity_id: int,
    dedup_key: str,
) -> Optional[dict]:
    """Create an alert only if no unresolved alert exists for dedup_key; otherwise update it."""
    existing = conn.execute(
        "SELECT * FROM notifications WHERE business_id = ? AND dedup_key = ? AND is_resolved = 0",
        (business_id, dedup_key),
    ).fetchone()
    now = utc_now_iso()
    if existing:
        conn.execute(
            """
            UPDATE notifications
            SET title = ?, description = ?, priority = ?, created_at = ?
            WHERE id = ?
            """,
            (title, description, priority, now, existing["id"]),
        )
        return None

    cur = conn.execute(
        """
        INSERT INTO notifications (
            business_id, title, description, priority, category,
            related_entity_type, related_entity_id, dedup_key, is_read, is_resolved, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
        """,
        (
            business_id,
            title,
            description,
            priority,
            category,
            related_entity_type,
            related_entity_id,
            dedup_key,
            now,
        ),
    )
    row = conn.execute("SELECT * FROM notifications WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row) if row else None


def resolve_alert(conn, business_id: int, dedup_key: str) -> None:
    conn.execute(
        "UPDATE notifications SET is_resolved = 1 WHERE business_id = ? AND dedup_key = ? AND is_resolved = 0",
        (business_id, dedup_key),
    )


def sync_product_alert(conn, business_id: int, product_row) -> Optional[dict]:
    dedup_key = f"low_stock:product:{product_row['id']}"
    qty = product_row["quantity"]
    threshold = product_row["reorder_threshold"]
    if qty < threshold:
        priority = "critical" if qty <= max(1, threshold // 2) else "high"
        return upsert_unresolved_alert(
            conn,
            business_id=business_id,
            title=f"Low Stock: {product_row['name']}",
            description=f"Available quantity ({qty} {product_row['unit']}) is below reorder threshold ({threshold} {product_row['unit']}).",
            priority=priority,
            category="inventory",
            related_entity_type="product",
            related_entity_id=product_row["id"],
            dedup_key=dedup_key,
        )
    resolve_alert(conn, business_id, dedup_key)
    return None


def sync_order_alert(conn, business_id: int, order_row) -> Optional[dict]:
    dedup_key = f"delayed_order:order:{order_row['id']}"
    today_str = date.today().isoformat()
    is_past_due = (
        order_row["status"] != "delivered"
        and order_row["expected_delivery_date"] < today_str
    )
    if order_row["status"] == "delayed" or is_past_due:
        if order_row["status"] != "delayed" and is_past_due:
            conn.execute(
                "UPDATE orders SET status = 'delayed', updated_at = ? WHERE id = ?",
                (utc_now_iso(), order_row["id"]),
            )
        return upsert_unresolved_alert(
            conn,
            business_id=business_id,
            title=f"Delayed Shipment: {order_row['order_number']}",
            description=(
                f"{order_row['title']} was due on {order_row['expected_delivery_date']}."
                if is_past_due
                else f"{order_row['title']} is marked as delayed. Expected delivery: {order_row['expected_delivery_date']}."
            ),
            priority="critical",
            category="supply_chain",
            related_entity_type="order",
            related_entity_id=order_row["id"],
            dedup_key=dedup_key,
        )
    resolve_alert(conn, business_id, dedup_key)
    return None


def sync_customer_alert(conn, business_id: int, customer_row) -> Optional[dict]:
    dedup_key = f"overdue_followup:customer:{customer_row['id']}"
    today_str = date.today().isoformat()
    if customer_row["status"] in ("lead", "prospect", "at_risk") and customer_row["follow_up_date"] < today_str:
        priority = "high" if customer_row["status"] == "at_risk" else "medium"
        return upsert_unresolved_alert(
            conn,
            business_id=business_id,
            title=f"Overdue Follow-up: {customer_row['company_name']}",
            description=f"Follow-up date {customer_row['follow_up_date']} has passed. Topic: {customer_row['enquiry_topic']}.",
            priority=priority,
            category="crm",
            related_entity_type="customer",
            related_entity_id=customer_row["id"],
            dedup_key=dedup_key,
        )
    resolve_alert(conn, business_id, dedup_key)
    return None


def raise_overdue_alerts(conn) -> List[dict]:
    """
    Flag orders and follow-ups whose date has passed since they were last saved.
    Anything already flagged is left alone, so existing alerts keep their original time.
    """
    today_str = date.today().isoformat()
    orders = conn.execute(
        "SELECT * FROM orders WHERE status NOT IN ('delivered', 'delayed') AND expected_delivery_date < ?",
        (today_str,),
    ).fetchall()
    customers = conn.execute(
        """
        SELECT * FROM customers c
        WHERE c.status IN ('lead', 'prospect', 'at_risk') AND c.follow_up_date < ?
          AND NOT EXISTS (
              SELECT 1 FROM notifications n
              WHERE n.business_id = c.business_id
                AND n.dedup_key = 'overdue_followup:customer:' || c.id
                AND n.is_resolved = 0
          )
        """,
        (today_str,),
    ).fetchall()
    alerts = [sync_order_alert(conn, o["business_id"], o) for o in orders]
    alerts += [sync_customer_alert(conn, c["business_id"], c) for c in customers]
    return [a for a in alerts if a]


def count_workforce(conn, business_id: int, day: str) -> int:
    """Active employees, plus anyone on leave who has a record that day: without them, attendance can pass 100%."""
    return conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM employees e
        WHERE e.business_id = ? AND (
            e.status = 'active'
            OR EXISTS (SELECT 1 FROM attendance a WHERE a.employee_id = e.id AND a.attendance_date = ?)
        )
        """,
        (business_id, day),
    ).fetchone()["cnt"]


def generate_ai_insights(conn, business_id: int) -> Dict[str, Any]:
    """
    Generate grounded operational insights strictly from actual database records.
    Distinguishes observed database facts from AI-generated recommendations.
    """
    today_str = date.today().isoformat()
    insights: List[Dict[str, Any]] = []

    # 1. Inventory & Stock Replenishment Insights
    low_stock_rows = conn.execute(
        """
        SELECT p.*, s.name AS supplier_name, s.lead_time_days
        FROM products p
        LEFT JOIN suppliers s ON s.id = p.supplier_id
        WHERE p.business_id = ? AND p.quantity < p.reorder_threshold
        ORDER BY (p.reorder_threshold - p.quantity) DESC
        """,
        (business_id,),
    ).fetchall()

    total_products = conn.execute(
        "SELECT COUNT(*) AS cnt, COALESCE(SUM(quantity * unit_price), 0) AS val FROM products WHERE business_id = ?",
        (business_id,),
    ).fetchone()

    if low_stock_rows:
        top_item = low_stock_rows[0]
        deficit = top_item["reorder_threshold"] - top_item["quantity"]
        recommended_order_qty = max(top_item["reorder_threshold"] * 2 - top_item["quantity"], deficit + 10)
        lead_time = top_item["lead_time_days"] or 7
        supplier_label = top_item["supplier_name"] or "assigned supplier"
        insights.append({
            "id": "insight-inv-replenish",
            "domain": "inventory",
            "priority": "critical" if top_item["quantity"] <= top_item["reorder_threshold"] // 2 else "high",
            "title": f"Replenishment Priority: {top_item['name']} ({top_item['sku']})",
            "observed_data": (
                f"{len(low_stock_rows)} of {total_products['cnt']} SKUs are currently below reorder threshold. "
                f"{top_item['name']} has {top_item['quantity']} {top_item['unit']} available vs. a threshold of "
                f"{top_item['reorder_threshold']} {top_item['unit']} (deficit: {deficit})."
            ),
            "ai_recommendation": (
                f"Issue a purchase order for {recommended_order_qty} {top_item['unit']} from {supplier_label} "
                f"to restore a 2x safety buffer, accounting for the recorded {lead_time}-day supplier lead time."
            ),
            "explanation": "Derived directly from current product quantity, reorder_threshold, and linked supplier lead_time_days.",
        })
    else:
        insights.append({
            "id": "insight-inv-healthy",
            "domain": "inventory",
            "priority": "low",
            "title": "Inventory Stock Levels Within Thresholds",
            "observed_data": (
                f"All {total_products['cnt']} tracked SKUs (total value ${total_products['val']:,.2f}) "
                "are at or above their configured reorder thresholds."
            ),
            "ai_recommendation": "Maintain current cycle-count cadence and review reorder thresholds quarterly against outbound velocity.",
            "explanation": "Verified zero products where quantity < reorder_threshold.",
        })

    # 2. Supply Chain Delay Summary
    delayed_orders = conn.execute(
        """
        SELECT o.*, s.name AS supplier_name
        FROM orders o
        LEFT JOIN suppliers s ON s.id = o.supplier_id
        WHERE o.business_id = ? AND (o.status = 'delayed' OR (o.status != 'delivered' AND o.expected_delivery_date < ?))
        ORDER BY o.expected_delivery_date ASC
        """,
        (business_id, today_str),
    ).fetchall()

    active_orders_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM orders WHERE business_id = ? AND status != 'delivered'",
        (business_id,),
    ).fetchone()["cnt"]

    if delayed_orders:
        delayed_value = sum(o["total_amount"] for o in delayed_orders)
        first_delayed = delayed_orders[0]
        insights.append({
            "id": "insight-sc-delays",
            "domain": "supply_chain",
            "priority": "critical",
            "title": f"Supply Chain Bottleneck: {len(delayed_orders)} Delayed Shipment(s)",
            "observed_data": (
                f"{len(delayed_orders)} of {active_orders_count} active orders are delayed, representing "
                f"${delayed_value:,.2f} in pending inbound value. Oldest delayed order: {first_delayed['order_number']} "
                f"(expected {first_delayed['expected_delivery_date']}, carrier: {first_delayed['carrier']})."
            ),
            "ai_recommendation": (
                f"Contact {first_delayed['supplier_name'] or 'supplier'} and {first_delayed['carrier']} for revised ETA on "
                f"{first_delayed['order_number']}, and cross-check if affected SKUs have low warehouse buffers."
            ),
            "explanation": "Calculated from orders with status='delayed' or expected_delivery_date < current date.",
        })

    # 3. CRM Follow-Up Suggestions
    overdue_customers = conn.execute(
        """
        SELECT * FROM customers
        WHERE business_id = ? AND status IN ('lead', 'prospect', 'at_risk') AND follow_up_date < ?
        ORDER BY estimated_value DESC
        """,
        (business_id, today_str),
    ).fetchall()

    if overdue_customers:
        pipeline_at_risk = sum(c["estimated_value"] for c in overdue_customers)
        top_cust = overdue_customers[0]
        insights.append({
            "id": "insight-crm-followup",
            "domain": "crm",
            "priority": "high",
            "title": f"CRM Action Needed: {len(overdue_customers)} Overdue Follow-Up(s)",
            "observed_data": (
                f"{len(overdue_customers)} active pipeline accounts have passed their scheduled follow-up date, "
                f"totaling ${pipeline_at_risk:,.2f} in estimated value. Highest-value overdue account: "
                f"{top_cust['company_name']} (${top_cust['estimated_value']:,.2f}, due {top_cust['follow_up_date']})."
            ),
            "ai_recommendation": (
                f"Prioritize outreach to {top_cust['contact_name']} at {top_cust['company_name']} regarding "
                f"'{top_cust['enquiry_topic']}', then log the interaction with a next follow-up date."
            ),
            "explanation": "Identified from customers in lead/prospect/at_risk stages with follow_up_date < today.",
        })

    # 4. Attendance & Workforce Summary
    att_rows = conn.execute(
        """
        SELECT status, COUNT(*) AS cnt
        FROM attendance
        WHERE business_id = ? AND attendance_date = ?
        GROUP BY status
        """,
        (business_id, today_str),
    ).fetchall()
    att_map = {r["status"]: r["cnt"] for r in att_rows}
    total_emp = count_workforce(conn, business_id, today_str)
    present_cnt = att_map.get("present", 0) + att_map.get("late", 0) + att_map.get("half_day", 0)
    absent_cnt = att_map.get("absent", 0)
    late_cnt = att_map.get("late", 0)
    unrecorded_cnt = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM employees e
        WHERE e.business_id = ? AND e.status = 'active'
          AND NOT EXISTS (SELECT 1 FROM attendance a WHERE a.employee_id = e.id AND a.attendance_date = ?)
        """,
        (business_id, today_str),
    ).fetchone()["cnt"]
    rate = round((present_cnt / total_emp) * 100, 1) if total_emp > 0 else 0.0

    if absent_cnt > 0 or late_cnt > 0:
        attendance_advice = (
            "Review shift handoff coverage for absent or late personnel and ensure any manual attendance corrections "
            "are documented in the audit log."
        )
    elif unrecorded_cnt > 0:
        attendance_advice = (
            f"{unrecorded_cnt} of {total_emp} employees have no attendance record yet today. "
            "Record their attendance before relying on this rate."
        )
    else:
        attendance_advice = "Attendance is at full operational capacity today; no staffing adjustments needed."

    insights.append({
        "id": "insight-hr-attendance",
        "domain": "attendance",
        "priority": "medium" if (absent_cnt > 1 or late_cnt > 1) else "low",
        "title": f"Workforce Attendance Rate: {rate}% Today",
        "observed_data": (
            f"{present_cnt} of {total_emp} employees recorded present/late/half-day today "
            f"({late_cnt} late, {absent_cnt} absent, {unrecorded_cnt} not recorded yet)."
        ),
        "ai_recommendation": attendance_advice,
        "explanation": "Computed from today's attendance records. Employees on leave count only if they have one.",
    })

    # 5. Operational Trend Analysis (Recent Transactions)
    tx_stats = conn.execute(
        """
        SELECT transaction_type, COUNT(*) AS cnt, COALESCE(SUM(ABS(quantity_delta)), 0) AS total_units
        FROM inventory_transactions
        WHERE business_id = ?
        GROUP BY transaction_type
        """,
        (business_id,),
    ).fetchall()
    tx_summary = {r["transaction_type"]: (r["cnt"], r["total_units"]) for r in tx_stats}
    in_cnt, in_units = tx_summary.get("stock_in", (0, 0))
    out_cnt, out_units = tx_summary.get("stock_out", (0, 0))

    insights.append({
        "id": "insight-ops-trend",
        "domain": "operations",
        "priority": "medium" if out_units > in_units else "low",
        "title": "Inventory Throughput Balance",
        "observed_data": (
            f"Recorded {in_cnt} stock-in movements (+{in_units} units) vs. {out_cnt} stock-out movements "
            f"(-{out_units} units) across tracked transaction history."
        ),
        "ai_recommendation": (
            "Net unit outflow exceeds inflow; verify upcoming purchase orders align with consumption velocity."
            if out_units > in_units
            else "Inbound replenishment is keeping pace with or exceeding outbound consumption."
        ),
        "explanation": "Aggregated directly from inventory_transactions without synthetic extrapolation.",
    })

    return {
        "generated_at": utc_now_iso(),
        "data_source": "live_database",
        "methodology_note": (
            "All statistics in 'observed_data' are queried directly from the OPERIX database. "
            "Items in 'ai_recommendation' are rule-assisted operational suggestions derived from those records."
        ),
        "insights": insights,
    }
