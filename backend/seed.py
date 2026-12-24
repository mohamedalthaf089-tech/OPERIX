from datetime import datetime, timedelta, timezone

from auth import hash_password
from database import db_session, init_db
from hosting import ON_VERCEL


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def seed_database(force: bool = False) -> bool:
    """Seed initial enterprise demonstration data if the database is empty."""
    init_db()
    with db_session() as conn:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM businesses").fetchone()["cnt"]
        if existing > 0 and not force:
            return False

        if force:
            for table in [
                "activity_logs",
                "notifications",
                "orders",
                "attendance",
                "employees",
                "customer_interactions",
                "customers",
                "inventory_transactions",
                "products",
                "suppliers",
                "users",
                "businesses",
            ]:
                conn.execute(f"DELETE FROM {table}")

        now = datetime.now(timezone.utc)
        today_str = now.date().isoformat()

        # 1. Business
        cur = conn.execute(
            "INSERT INTO businesses (name, industry, tagline, created_at) VALUES (?, ?, ?, ?)",
            ("Apex Industrial Systems", "Manufacturing & Global Logistics", "Optimize. Connect. Operate.", _iso(now - timedelta(days=120))),
        )
        business_id = cur.lastrowid

        # 2. Users (Administrator, Manager, Staff)
        def demo_hash(email: str, password: str) -> str:
            # Sessions depend on the stored password. On Vercel it has to come out the same every time the database
            # is made again, or everyone would be signed out. These passwords are public, so that gives nothing away.
            return hash_password(password, salt=email if ON_VERCEL else None)

        users_data = [
            ("admin@operix.io", "Elena Vance", demo_hash("admin@operix.io", "OperixAdmin!2026"), "administrator", "Executive Operations"),
            ("manager@operix.io", "Marcus Chen", demo_hash("manager@operix.io", "OperixManager!2026"), "manager", "Supply Chain & Inventory"),
            ("staff@operix.io", "Priya Nair", demo_hash("staff@operix.io", "OperixStaff!2026"), "staff", "Warehouse Floor"),
        ]
        user_ids = {}
        for email, name, pw_hash, role, dept in users_data:
            u_cur = conn.execute(
                """
                INSERT INTO users (business_id, email, full_name, password_hash, role, department, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (business_id, email, name, pw_hash, role, dept, _iso(now - timedelta(days=90))),
            )
            user_ids[role] = u_cur.lastrowid

        # 3. Suppliers
        suppliers_data = [
            ("Kestrel Precision Metals", "Henrik Lindqvist", "orders@kestrelmetals.com", "+1-312-555-0142", "USA", 5, 4.8, "preferred"),
            ("Vortex Semiconductor Corp", "Aiko Tanaka", "supply@vortexsemi.jp", "+81-3-5555-0193", "Japan", 12, 4.6, "preferred"),
            ("Nordic Polymer Works", "Soren Berg", "logistics@nordicpolymer.se", "+46-8-555-0177", "Sweden", 9, 4.3, "active"),
            ("Atlas Packaging & Freight", "Carlos Mendez", "dispatch@atlaspack.mx", "+52-55-5550-0128", "Mexico", 4, 4.1, "under_review"),
        ]
        supplier_ids = []
        for s in suppliers_data:
            s_cur = conn.execute(
                """
                INSERT INTO suppliers (business_id, name, contact_name, email, phone, country, lead_time_days, rating, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_id, *s, _iso(now - timedelta(days=80))),
            )
            supplier_ids.append(s_cur.lastrowid)

        # 4. Products (some healthy, some near threshold, some below threshold)
        products_data = [
            (supplier_ids[0], "CNC Titanium Spindle Shaft", "OPX-CNC-101", "Machining", 42, 485.00, 15, "units", "Bay A-01"),
            (supplier_ids[1], "Industrial Servo Controller v4", "OPX-SRV-204", "Electronics", 9, 1240.00, 15, "units", "Vault E-12"),
            (supplier_ids[2], "High-Density Thermal Gasket Roll", "OPX-THM-309", "Consumables", 128, 64.50, 40, "rolls", "Rack C-04"),
            (supplier_ids[0], "Hydraulic Pressure Valve 350Bar", "OPX-HYD-412", "Hydraulics", 18, 310.00, 20, "units", "Bay B-07"),
            (supplier_ids[1], "Edge IoT Telemetry Gateway", "OPX-IOT-518", "Electronics", 34, 690.00, 12, "units", "Vault E-03"),
            (supplier_ids[3], "Reinforced Export Pallet Crate", "OPX-PKG-602", "Packaging", 215, 28.00, 60, "crates", "Dock D-02"),
            (supplier_ids[2], "Carbon-Fiber Drive Belt 2400mm", "OPX-BLT-715", "Machining", 6, 195.00, 12, "units", "Bay A-09"),
            (supplier_ids[0], "Precision Laser Alignment Sensor", "OPX-SEN-820", "Robotics", 27, 875.00, 10, "units", "Vault E-08"),
        ]
        product_ids = []
        for p in products_data:
            p_cur = conn.execute(
                """
                INSERT INTO products (
                    business_id, supplier_id, name, sku, category, quantity, unit_price,
                    reorder_threshold, unit, location, updated_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_id, *p, _iso(now - timedelta(hours=6)), _iso(now - timedelta(days=60))),
            )
            product_ids.append(p_cur.lastrowid)

        # 5. Inventory Transactions (last 14 days for movement chart)
        tx_seed = [
            (product_ids[0], "stock_in", 25, 17, 42, "Scheduled replenishment PO-9012", user_ids["manager"], 6),
            (product_ids[1], "stock_out", -11, 20, 9, "Assembly Line 2 batch allocation", user_ids["staff"], 5),
            (product_ids[2], "stock_in", 60, 68, 128, "Monthly consumables restock", user_ids["manager"], 4),
            (product_ids[3], "stock_out", -7, 25, 18, "Field service maintenance kit", user_ids["staff"], 3),
            (product_ids[4], "stock_in", 15, 19, 34, "Smart warehouse sensor rollout", user_ids["manager"], 2),
            (product_ids[5], "stock_out", -45, 260, 215, "EMEA export dispatch batch", user_ids["staff"], 2),
            (product_ids[6], "stock_out", -8, 14, 6, "Emergency conveyor replacement", user_ids["staff"], 1),
            (product_ids[7], "adjustment", 2, 25, 27, "Cycle count reconciliation", user_ids["administrator"], 1),
        ]
        for pid, ttype, delta, prev_q, new_q, reason, actor, days_ago in tx_seed:
            conn.execute(
                """
                INSERT INTO inventory_transactions (
                    business_id, product_id, transaction_type, quantity_delta,
                    previous_quantity, new_quantity, reason, performed_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_id, pid, ttype, delta, prev_q, new_q, reason, actor, _iso(now - timedelta(days=days_ago))),
            )

        # 6. Customers & Interactions (including overdue follow-up)
        customers_data = [
            ("Helios Automotive GmbH", "Lukas Weber", "l.weber@helios-auto.de", "+49-89-5550-441", "active", "Annual servo controller supply contract", (now.date() + timedelta(days=4)).isoformat(), 145000.0, user_ids["manager"], "Key Tier-1 OEM partner."),
            ("Meridian Cold Chain Logistics", "Sarah Jenkins", "sjenkins@meridiancold.com", "+1-404-555-0188", "prospect", "IoT telemetry gateway pilot for 12 depots", (now.date() - timedelta(days=2)).isoformat(), 68000.0, user_ids["manager"], "Requested updated SLA & volume pricing."),
            ("Pacific Rim Retail Group", "David Lim", "dlim@pacificrimretail.sg", "+65-6555-0134", "lead", "Automated warehouse pallet tracking", (now.date() - timedelta(days=1)).isoformat(), 92000.0, user_ids["staff"], "Inbound enquiry from Q4 expo."),
            ("Vanguard Aerospace Parts", "Claire Moreau", "cmoreau@vanguard-aero.fr", "+33-1-5550-2290", "at_risk", "CNC spindle tolerance certification", (now.date() + timedelta(days=1)).isoformat(), 210000.0, user_ids["administrator"], "Needs QA audit report before renewal."),
            ("Summit Heavy Equipment", "Rajesh Patel", "rpatel@summitheavy.in", "+91-22-5550-7781", "active", "Hydraulic valve recurring quarterly order", (now.date() + timedelta(days=10)).isoformat(), 112000.0, user_ids["manager"], "Consistent on-time payer."),
        ]
        customer_ids = []
        for c in customers_data:
            c_cur = conn.execute(
                """
                INSERT INTO customers (
                    business_id, company_name, contact_name, email, phone, status,
                    enquiry_topic, follow_up_date, estimated_value, assigned_to, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_id, *c, _iso(now - timedelta(days=30)), _iso(now - timedelta(days=1))),
            )
            customer_ids.append(c_cur.lastrowid)

        interactions_data = [
            (customer_ids[0], "meeting", "Q4 volume forecast review", "Confirmed 120 servo units for Q1", user_ids["manager"], 3),
            (customer_ids[1], "enquiry", "Requested API telemetry integration specs", "Pending follow-up call", user_ids["manager"], 4),
            (customer_ids[3], "call", "Discussed ISO-9001 spindle tolerance docs", "Escalated to QA engineering", user_ids["administrator"], 2),
        ]
        for cid, itype, summary, outcome, actor, days_ago in interactions_data:
            conn.execute(
                """
                INSERT INTO customer_interactions (
                    business_id, customer_id, interaction_type, summary, outcome, created_by, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (business_id, cid, itype, summary, outcome, actor, _iso(now - timedelta(days=days_ago))),
            )

        # 7. Employees & Attendance
        employees_data = [
            ("EMP-1001", "Marcus Chen", "marcus.chen@apexindustrial.io", "Operations", "Operations Manager", "active"),
            ("EMP-1002", "Priya Nair", "priya.nair@apexindustrial.io", "Warehouse", "Inventory Specialist", "active"),
            ("EMP-1003", "Jordan Brooks", "jordan.brooks@apexindustrial.io", "Logistics", "Fleet Coordinator", "active"),
            ("EMP-1004", "Sofia Rodriguez", "sofia.rodriguez@apexindustrial.io", "Engineering", "Automation Lead", "active"),
            ("EMP-1005", "Liam O'Connor", "liam.oconnor@apexindustrial.io", "Quality", "QA Inspector", "active"),
            ("EMP-1006", "Nadia Al-Mansoor", "nadia.almansoor@apexindustrial.io", "Warehouse", "Shift Supervisor", "active"),
            ("EMP-1007", "Kenji Sato", "kenji.sato@apexindustrial.io", "Engineering", "Robotics Technician", "on_leave"),
            ("EMP-1008", "Hannah Abbott", "hannah.abbott@apexindustrial.io", "Sales", "Enterprise Account Lead", "active"),
        ]
        emp_ids = []
        for e in employees_data:
            e_cur = conn.execute(
                """
                INSERT INTO employees (
                    business_id, employee_code, full_name, email, department, designation, status, joined_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_id, *e, (now.date() - timedelta(days=365)).isoformat(), _iso(now - timedelta(days=90))),
            )
            emp_ids.append(e_cur.lastrowid)

        # Attendance for last 5 days + today
        for day_offset in range(4, -1, -1):
            d_str = (now.date() - timedelta(days=day_offset)).isoformat()
            for idx, eid in enumerate(emp_ids):
                if idx == 6:
                    st, cin, cout, note = ("absent", None, None, "Approved medical leave")
                elif idx == 4 and day_offset == 0:
                    st, cin, cout, note = ("late", "09:42", None, "Transit delay reported")
                elif idx == 2 and day_offset == 1:
                    st, cin, cout, note = ("half_day", "08:55", "13:10", "Offsite depot inspection")
                else:
                    st = "present"
                    cin = "08:45"
                    cout = "17:30" if day_offset > 0 else None
                    note = ""
                conn.execute(
                    """
                    INSERT INTO attendance (
                        business_id, employee_id, attendance_date, status, check_in, check_out, notes, corrected_by, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)
                    """,
                    (business_id, eid, d_str, st, cin, cout, note, _iso(now - timedelta(days=day_offset))),
                )

        # 8. Orders & Shipments (including delayed order)
        orders_data = [
            (supplier_ids[1], "PO-2026-8841", "Q1 Servo Controller Batch", "25x Industrial Servo Controller v4", 31000.0, "delayed", (now.date() - timedelta(days=14)).isoformat(), (now.date() - timedelta(days=2)).isoformat(), None, "TRK-VTX-99210", "Pacific Air Cargo", "Customs clearance hold at Port of LA"),
            (supplier_ids[0], "PO-2026-8854", "Titanium Spindle Replenishment", "30x CNC Titanium Spindle Shaft", 14550.0, "in_transit", (now.date() - timedelta(days=5)).isoformat(), (now.date() + timedelta(days=2)).isoformat(), None, "TRK-KST-44102", "Operix Freight", "En route to Chicago Hub"),
            (supplier_ids[2], "PO-2026-8860", "Thermal Gasket & Drive Belts", "50x Thermal Gasket Roll, 20x Drive Belt", 7125.0, "dispatched", (now.date() - timedelta(days=3)).isoformat(), (now.date() + timedelta(days=5)).isoformat(), None, "TRK-NRD-77319", "Nordic Sea Express", "Departed Gothenburg terminal"),
            (supplier_ids[3], "PO-2026-8865", "Export Pallet Crates", "150x Reinforced Export Pallet Crate", 4200.0, "processing", (now.date() - timedelta(days=1)).isoformat(), (now.date() + timedelta(days=3)).isoformat(), None, "TRK-ATL-11805", "Atlas Ground", "Awaiting dock loading"),
            (supplier_ids[0], "PO-2026-8820", "Laser Sensor Calibration Kit", "12x Precision Laser Alignment Sensor", 10500.0, "delivered", (now.date() - timedelta(days=18)).isoformat(), (now.date() - timedelta(days=8)).isoformat(), (now.date() - timedelta(days=9)).isoformat(), "TRK-KST-30911", "Operix Freight", "Signed & received at Vault E-08"),
        ]
        order_ids = []
        for o in orders_data:
            o_cur = conn.execute(
                """
                INSERT INTO orders (
                    business_id, supplier_id, order_number, title, items_summary, total_amount,
                    status, order_date, expected_delivery_date, actual_delivery_date,
                    tracking_code, carrier, notes, updated_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_id, *o, _iso(now - timedelta(hours=3)), _iso(now - timedelta(days=5))),
            )
            order_ids.append(o_cur.lastrowid)

        # 9. Initial Notifications (deduplicated)
        notifications_data = [
            ("Low Stock: Industrial Servo Controller v4", "Available quantity (9 units) is below reorder threshold (15 units).", "critical", "inventory", "product", product_ids[1], f"low_stock:product:{product_ids[1]}"),
            ("Low Stock: Hydraulic Pressure Valve 350Bar", "Available quantity (18 units) is below reorder threshold (20 units).", "high", "inventory", "product", product_ids[3], f"low_stock:product:{product_ids[3]}"),
            ("Low Stock: Carbon-Fiber Drive Belt 2400mm", "Available quantity (6 units) is below reorder threshold (12 units).", "critical", "inventory", "product", product_ids[6], f"low_stock:product:{product_ids[6]}"),
            ("Delayed Shipment: PO-2026-8841", "Q1 Servo Controller Batch passed expected delivery date by 2 days.", "critical", "supply_chain", "order", order_ids[0], f"delayed_order:order:{order_ids[0]}"),
            ("Overdue Follow-up: Meridian Cold Chain Logistics", "Scheduled follow-up date was 2 days ago. Topic: IoT telemetry gateway pilot.", "high", "crm", "customer", customer_ids[1], f"overdue_followup:customer:{customer_ids[1]}"),
            ("Overdue Follow-up: Pacific Rim Retail Group", "Scheduled follow-up date was yesterday. Topic: Automated warehouse pallet tracking.", "medium", "crm", "customer", customer_ids[2], f"overdue_followup:customer:{customer_ids[2]}"),
        ]
        for title, desc, prio, cat, etype, eid, dkey in notifications_data:
            conn.execute(
                """
                INSERT INTO notifications (
                    business_id, title, description, priority, category,
                    related_entity_type, related_entity_id, dedup_key, is_read, is_resolved, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
                """,
                (business_id, title, desc, prio, cat, etype, eid, dkey, _iso(now - timedelta(hours=2))),
            )

        # 10. Activity Logs (clearly marking seeded/demo baseline)
        logs_data = [
            (user_ids["administrator"], "Elena Vance", "SYSTEM_SEED", "business", business_id, "Initialized OPERIX workspace with baseline enterprise demonstration dataset.", 1, 24),
            (user_ids["manager"], "Marcus Chen", "STOCK_IN", "product", product_ids[4], "Received 15 units of Edge IoT Telemetry Gateway (PO-9018).", 1, 12),
            (user_ids["staff"], "Priya Nair", "STOCK_OUT", "product", product_ids[6], "Issued 8 units of Carbon-Fiber Drive Belt 2400mm for conveyor maintenance.", 1, 6),
            (user_ids["manager"], "Marcus Chen", "SHIPMENT_FLAGGED", "order", order_ids[0], "Marked PO-2026-8841 as Delayed due to customs clearance hold.", 1, 3),
        ]
        for uid, actor, action, etype, eid, details, is_sim, hrs_ago in logs_data:
            conn.execute(
                """
                INSERT INTO activity_logs (
                    business_id, user_id, actor_name, action, entity_type, entity_id, details, is_simulated, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (business_id, uid, actor, action, etype, eid, details, is_sim, _iso(now - timedelta(hours=hrs_ago))),
            )

    return True


if __name__ == "__main__":
    created = seed_database(force=False)
    print("Seeded database:" if created else "Database already populated.")
