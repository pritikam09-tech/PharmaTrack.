from datetime import date
import streamlit as st
import pandas as pd
from database import get_connection
from auth import require_login

# Page configuration
st.set_page_config(
    page_title="PharmaTrack",
    page_icon="💊",
    layout="wide"
)

# Require authentication before showing inventory pages
require_login(st)

# Sidebar navigation
st.sidebar.title("💊 PharmaTrack")
st.sidebar.caption("Pharmacy Inventory Management")

page = st.sidebar.radio(
    "MAIN MENU",
    [
        "Dashboard",
        "Medicine Management",
        "Supplier Management",
        "Stock Management",
        "Expiry Monitoring",
        "Reports"
    ]
)

# Dashboard page
if page == "Dashboard":

    st.title("📊 PharmaTrack Dashboard")
    st.write("A real-time overview of your pharmacy inventory.")

    conn = get_connection()

    try:
        # Main inventory figures
        total_medicines = conn.execute(
            "SELECT COUNT(*) FROM medicines"
        ).fetchone()[0]

        total_suppliers = conn.execute(
            "SELECT COUNT(*) FROM suppliers"
        ).fetchone()[0]

        total_stock = conn.execute(
            "SELECT COALESCE(SUM(quantity), 0) FROM batches"
        ).fetchone()[0]

        total_inventory_value = conn.execute("""
            SELECT COALESCE(SUM(b.quantity * m.unit_price), 0)
            FROM batches b
            JOIN medicines m ON m.medicine_id = b.medicine_id
        """).fetchone()[0]

        # Low-stock medicines: current quantity is at or below reorder level
        low_stock = conn.execute("""
            SELECT COUNT(*)
            FROM (
                SELECT m.medicine_id
                FROM medicines m
                LEFT JOIN batches b
                    ON m.medicine_id = b.medicine_id
                GROUP BY m.medicine_id, m.reorder_level
                HAVING COALESCE(SUM(b.quantity), 0) <= m.reorder_level
            )
        """).fetchone()[0]

        # Batches that are already expired
        expired_batches = conn.execute("""
            SELECT COUNT(*)
            FROM batches
            WHERE quantity > 0
              AND date(expiry_date) < date('now')
        """).fetchone()[0]

        # Batches expiring within the next 90 days, excluding expired batches
        expiring_batches = conn.execute("""
            SELECT COUNT(*)
            FROM batches
            WHERE quantity > 0
              AND date(expiry_date) BETWEEN date('now')
                  AND date('now', '+90 days')
        """).fetchone()[0]

        # Detailed inventory with calculated stock status and value
        inventory = pd.read_sql_query("""
            SELECT
                m.medicine_id AS 'Medicine ID',
                m.medicine_name AS 'Medicine Name',
                m.category AS 'Category',
                m.dosage AS 'Dosage',
                COALESCE(SUM(b.quantity), 0) AS 'Available Stock',
                m.unit AS 'Unit',
                m.reorder_level AS 'Reorder Level',
                m.unit_price AS 'Unit Price (RM)',
                ROUND(
                    COALESCE(SUM(b.quantity), 0) * m.unit_price,
                    2
                ) AS 'Inventory Value (RM)',
                CASE
                    WHEN COALESCE(SUM(b.quantity), 0) = 0
                        THEN 'Out of Stock'
                    WHEN COALESCE(SUM(b.quantity), 0) <= m.reorder_level
                        THEN 'Low Stock'
                    ELSE 'In Stock'
                END AS 'Stock Status'
            FROM medicines m
            LEFT JOIN batches b
                ON m.medicine_id = b.medicine_id
            GROUP BY
                m.medicine_id,
                m.medicine_name,
                m.category,
                m.dosage,
                m.unit,
                m.reorder_level,
                m.unit_price
            ORDER BY m.medicine_name
        """, conn)

        # Stock quantity grouped by medicine category
        category_stock = pd.read_sql_query("""
            SELECT
                m.category AS Category,
                COALESCE(SUM(b.quantity), 0) AS 'Total Stock'
            FROM medicines m
            LEFT JOIN batches b
                ON m.medicine_id = b.medicine_id
            GROUP BY m.category
            ORDER BY SUM(COALESCE(b.quantity, 0)) DESC
        """, conn)

        # Low-stock and out-of-stock records
        low_stock_records = inventory[
            inventory["Stock Status"].isin(["Low Stock", "Out of Stock"])
        ].copy()

        # Expired and soon-to-expire batches
        expiry_alerts = pd.read_sql_query("""
            SELECT
                m.medicine_name AS 'Medicine',
                b.batch_number AS 'Batch Number',
                COALESCE(s.supplier_name, 'Unknown') AS 'Supplier',
                b.quantity AS 'Quantity',
                m.unit AS 'Unit',
                b.expiry_date AS 'Expiry Date',
                CAST(
                    julianday(date(b.expiry_date)) - julianday(date('now'))
                    AS INTEGER
                ) AS 'Days Remaining',
                CASE
                    WHEN date(b.expiry_date) < date('now')
                        THEN 'Expired'
                    ELSE 'Expiring Soon'
                END AS 'Expiry Status'
            FROM batches b
            JOIN medicines m
                ON m.medicine_id = b.medicine_id
            LEFT JOIN suppliers s
                ON s.supplier_id = b.supplier_id
            WHERE b.quantity > 0
              AND date(b.expiry_date) <= date('now', '+90 days')
            ORDER BY date(b.expiry_date)
        """, conn)

    finally:
        conn.close()

    # KPI summary
    st.subheader("📌 Inventory Summary")

    col1, col2, col3, col4, col5 = st.columns(5)

    col1.metric("Total Medicines", f"{total_medicines:,}")
    col2.metric("Total Suppliers", f"{total_suppliers:,}")
    col3.metric("Total Stock", f"{total_stock:,}")
    col4.metric("Low-Stock Medicines", f"{low_stock:,}")
    col5.metric(
        "Expiry Alerts",
        f"{expired_batches + expiring_batches:,}",
        help="Combined count of expired batches and batches expiring within 90 days."
    )

    st.metric(
        "Estimated Inventory Value",
        f"RM {total_inventory_value:,.2f}",
        help="Calculated as available batch quantity multiplied by the medicine unit price."
    )

    st.divider()

    # Category chart and stock alerts
    chart_col, alert_col = st.columns([1.1, 1])

    with chart_col:
        st.subheader("📦 Stock by Medicine Category")

        if category_stock.empty:
            st.info("No category data available yet.")
        else:
            category_chart = category_stock.set_index("Category")
            st.bar_chart(
                category_chart["Total Stock"],
                y_label="Quantity",
                x_label="Medicine Category"
            )

    with alert_col:
        st.subheader("⚠️ Stock Alerts")

        if low_stock_records.empty:
            st.success("All registered medicines are above their reorder levels.")
        else:
            st.warning(
                f"{len(low_stock_records)} medicine(s) need stock attention."
            )
            st.dataframe(
                low_stock_records[
                    ["Medicine Name", "Available Stock", "Reorder Level", "Stock Status"]
                ],
                use_container_width=True,
                hide_index=True
            )

    st.divider()

    # Expiry alert section
    st.subheader("🗓️ Expiry Monitoring")

    if expiry_alerts.empty:
        st.success("No expired or soon-to-expire batches detected.")
    else:
        if expired_batches > 0:
            st.error(f"{expired_batches} batch(es) have already expired.")
        if expiring_batches > 0:
            st.warning(
                f"{expiring_batches} batch(es) will expire within the next 90 days."
            )

        st.dataframe(
            expiry_alerts,
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    # Full inventory overview
    st.subheader("📋 Current Inventory Overview")

    if inventory.empty:
        st.info(
            "No medicines registered yet. "
            "Add medicines to start managing your inventory."
        )
    else:
        st.dataframe(
            inventory,
            use_container_width=True,
            hide_index=True
        )

# Medicine Management page
elif page == "Medicine Management":

    st.title("💊 Medicine Management")
    st.write("Register and manage pharmacy medicines.")

    st.divider()

    # Add medicine form
    st.subheader("➕ Register New Medicine")

    with st.form("medicine_form"):

        col1, col2 = st.columns(2)

        with col1:

            medicine_name = st.text_input(
                "Medicine Name",
                placeholder="e.g. Paracetamol"
            )

            category = st.selectbox(
                "Medicine Category",
                [
                    "Analgesic",
                    "Antibiotic",
                    "Antihistamine",
                    "Antacid",
                    "Antidiabetic",
                    "Vitamin/Supplement",
                    "Other"
                ]
            )

            dosage = st.text_input(
                "Dosage / Strength",
                placeholder="e.g. 500 mg"
            )

        with col2:

            unit = st.selectbox(
                "Stock Unit",
                [
                    "Tablet",
                    "Capsule",
                    "Bottle",
                    "Box",
                    "Strip",
                    "Vial",
                    "Ampoule",
                    "Tube",
                    "Other"
                ]
            )

            reorder_level = st.number_input(
                "Minimum Stock Level",
                min_value=0,
                value=10,
                step=1
            )

            unit_price = st.number_input(
                "Unit Price (RM)",
                min_value=0.0,
                value=0.0,
                step=0.10,
                format="%.2f"
            )

        submitted = st.form_submit_button(
            "Save Medicine",
            use_container_width=True
        )

        if submitted:

            if not medicine_name.strip():

                st.error("Please enter a medicine name.")

            else:

                conn = get_connection()

                try:

                    existing = conn.execute(
                        """
                        SELECT medicine_id
                        FROM medicines
                        WHERE LOWER(medicine_name) = LOWER(?)
                        AND LOWER(COALESCE(dosage, '')) = LOWER(?)
                        """,
                        (
                            medicine_name.strip(),
                            dosage.strip()
                        )
                    ).fetchone()

                    if existing:

                        st.warning(
                            "This medicine with the same dosage "
                            "is already registered."
                        )

                    else:

                        conn.execute(
                            """
                            INSERT INTO medicines (
                                medicine_name,
                                category,
                                dosage,
                                unit,
                                reorder_level,
                                unit_price
                            )
                            VALUES (?, ?, ?, ?, ?, ?)
                            """,
                            (
                                medicine_name.strip(),
                                category,
                                dosage.strip(),
                                unit,
                                reorder_level,
                                unit_price
                            )
                        )

                        conn.commit()

                        st.success(
                            "Medicine registered successfully!"
                        )

                finally:

                    conn.close()

    st.divider()

    # Registered medicine list
    st.subheader("📋 Registered Medicines")

    search = st.text_input(
        "🔍 Search Medicine",
        placeholder="Enter medicine name or category..."
    )

    conn = get_connection()

    try:

        if search.strip():

            medicines = pd.read_sql_query(
                """
                SELECT
                    medicine_id AS 'Medicine ID',
                    medicine_name AS 'Medicine Name',
                    category AS 'Category',
                    dosage AS 'Dosage',
                    unit AS 'Unit',
                    reorder_level AS 'Minimum Stock',
                    unit_price AS 'Price (RM)'
                FROM medicines
                WHERE medicine_name LIKE ?
                OR category LIKE ?
                ORDER BY medicine_name
                """,
                conn,
                params=(
                    f"%{search.strip()}%",
                    f"%{search.strip()}%"
                )
            )

        else:

            medicines = pd.read_sql_query(
                """
                SELECT
                    medicine_id AS 'Medicine ID',
                    medicine_name AS 'Medicine Name',
                    category AS 'Category',
                    dosage AS 'Dosage',
                    unit AS 'Unit',
                    reorder_level AS 'Minimum Stock',
                    unit_price AS 'Price (RM)'
                FROM medicines
                ORDER BY medicine_name
                """,
                conn
            )

    finally:

        conn.close()

    st.metric(
        "Total Registered Medicines",
        len(medicines)
    )

    if medicines.empty:

        st.info("No medicines found. Register your first medicine above.")

    else:

        st.dataframe(
            medicines,
            use_container_width=True,
            hide_index=True
        )

    # Edit or delete an existing medicine
    st.divider()
    st.subheader("✏️ Edit / Delete Medicine")

    conn = get_connection()
    try:
        medicine_records = conn.execute("""
            SELECT medicine_id, medicine_name, category, dosage,
                   unit, reorder_level, unit_price
            FROM medicines
            ORDER BY medicine_name
        """).fetchall()
    finally:
        conn.close()

    if medicine_records:
        medicine_labels = {
            f"{record[1]} ({record[3] or 'No dosage'}) - ID {record[0]}": record[0]
            for record in medicine_records
        }
        selected_medicine_label = st.selectbox(
            "Select medicine to manage",
            list(medicine_labels.keys()),
            key="manage_medicine_select"
        )
        selected_medicine_id = medicine_labels[selected_medicine_label]
        selected_medicine_record = next(
            record for record in medicine_records
            if record[0] == selected_medicine_id
        )

        with st.expander("Edit medicine details"):
            with st.form("edit_medicine_form"):
                edit_col1, edit_col2 = st.columns(2)
                with edit_col1:
                    edit_medicine_name = st.text_input(
                        "Medicine Name",
                        value=selected_medicine_record[1],
                        key=f"edit_med_name_{selected_medicine_id}"
                    )
                    edit_category = st.selectbox(
                        "Medicine Category",
                        ["Analgesic", "Antibiotic", "Antihistamine",
                         "Antacid", "Antidiabetic", "Vitamin/Supplement", "Other"],
                        index=(["Analgesic", "Antibiotic", "Antihistamine",
                                "Antacid", "Antidiabetic", "Vitamin/Supplement", "Other"]
                               .index(selected_medicine_record[2])
                               if selected_medicine_record[2] in
                               ["Analgesic", "Antibiotic", "Antihistamine",
                                "Antacid", "Antidiabetic", "Vitamin/Supplement", "Other"]
                               else 0),
                        key=f"edit_med_category_{selected_medicine_id}"
                    )
                    edit_dosage = st.text_input(
                        "Dosage / Strength",
                        value=selected_medicine_record[3] or "",
                        key=f"edit_med_dosage_{selected_medicine_id}"
                    )
                with edit_col2:
                    units = ["Tablet", "Capsule", "Bottle", "Box", "Strip",
                             "Vial", "Ampoule", "Tube", "Other"]
                    edit_unit = st.selectbox(
                        "Stock Unit",
                        units,
                        index=units.index(selected_medicine_record[4])
                        if selected_medicine_record[4] in units else 0,
                        key=f"edit_med_unit_{selected_medicine_id}"
                    )
                    edit_reorder_level = st.number_input(
                        "Minimum Stock Level",
                        min_value=0,
                        value=int(selected_medicine_record[5]),
                        step=1,
                        key=f"edit_med_reorder_{selected_medicine_id}"
                    )
                    edit_unit_price = st.number_input(
                        "Unit Price (RM)",
                        min_value=0.0,
                        value=float(selected_medicine_record[6]),
                        step=0.10,
                        format="%.2f",
                        key=f"edit_med_price_{selected_medicine_id}"
                    )

                save_medicine_changes = st.form_submit_button(
                    "Save Medicine Changes",
                    use_container_width=True
                )

                if save_medicine_changes:
                    if not edit_medicine_name.strip():
                        st.error("Medicine name cannot be empty.")
                    else:
                        conn = get_connection()
                        try:
                            duplicate = conn.execute("""
                                SELECT medicine_id FROM medicines
                                WHERE LOWER(medicine_name) = LOWER(?)
                                  AND LOWER(COALESCE(dosage, '')) = LOWER(?)
                                  AND medicine_id != ?
                            """, (
                                edit_medicine_name.strip(),
                                edit_dosage.strip(),
                                selected_medicine_id
                            )).fetchone()

                            if duplicate:
                                st.error("Another medicine with the same name and dosage already exists.")
                            else:
                                conn.execute("""
                                    UPDATE medicines
                                    SET medicine_name = ?, category = ?, dosage = ?,
                                        unit = ?, reorder_level = ?, unit_price = ?
                                    WHERE medicine_id = ?
                                """, (
                                    edit_medicine_name.strip(), edit_category,
                                    edit_dosage.strip(), edit_unit,
                                    edit_reorder_level, edit_unit_price,
                                    selected_medicine_id
                                ))
                                conn.commit()
                                st.success("Medicine details updated successfully.")
                                st.rerun()
                        finally:
                            conn.close()

        with st.expander("Delete medicine"):
            st.warning("A medicine can only be deleted if it has no stock batches linked to it.")
            confirm_medicine_delete = st.checkbox(
                "I confirm that I want to delete this medicine.",
                key=f"confirm_med_delete_{selected_medicine_id}"
            )
            if st.button(
                "Delete Selected Medicine",
                type="secondary",
                disabled=not confirm_medicine_delete,
                key=f"delete_med_{selected_medicine_id}"
            ):
                conn = get_connection()
                try:
                    linked_batches = conn.execute(
                        "SELECT COUNT(*) FROM batches WHERE medicine_id = ?",
                        (selected_medicine_id,)
                    ).fetchone()[0]
                    if linked_batches:
                        st.error(
                            f"Cannot delete this medicine because {linked_batches} stock batch(es) are linked to it. "
                            "Keep the record to protect inventory and transaction history."
                        )
                    else:
                        conn.execute(
                            "DELETE FROM medicines WHERE medicine_id = ?",
                            (selected_medicine_id,)
                        )
                        conn.commit()
                        st.success("Medicine deleted successfully.")
                        st.rerun()
                finally:
                    conn.close()
    else:
        st.info("There are no medicine records to edit or delete.")

# Supplier Management page
elif page == "Supplier Management":

    st.title("🚚 Supplier Management")

    st.write(
        "Register and manage pharmacy medicine suppliers."
    )

    st.divider()

    st.subheader("➕ Register New Supplier")

    with st.form("supplier_form"):

        supplier_name = st.text_input(
            "Supplier Name",
            placeholder="e.g. ABC Medical Supplies"
        )

        contact_person = st.text_input(
            "Contact Person",
            placeholder="Enter contact person's name"
        )

        col1, col2 = st.columns(2)

        with col1:

            phone = st.text_input(
                "Phone Number",
                placeholder="e.g. 012-0000000"
            )

        with col2:

            email = st.text_input(
                "Email Address",
                placeholder="e.g. sales@example.com"
            )

        submitted = st.form_submit_button(
            "Save Supplier",
            use_container_width=True
        )

        if submitted:

            if not supplier_name.strip():

                st.error("Please enter a supplier name.")

            else:

                conn = get_connection()

                try:

                    existing = conn.execute(
                        """
                        SELECT supplier_id
                        FROM suppliers
                        WHERE LOWER(supplier_name) = LOWER(?)
                        """,
                        (supplier_name.strip(),)
                    ).fetchone()

                    if existing:

                        st.warning(
                            "This supplier is already registered."
                        )

                    else:

                        conn.execute(
                            """
                            INSERT INTO suppliers (
                                supplier_name,
                                contact_person,
                                phone,
                                email
                            )
                            VALUES (?, ?, ?, ?)
                            """,
                            (
                                supplier_name.strip(),
                                contact_person.strip(),
                                phone.strip(),
                                email.strip()
                            )
                        )

                        conn.commit()

                        st.success(
                            "Supplier registered successfully!"
                        )

                finally:

                    conn.close()

    st.divider()

    st.subheader("📋 Registered Suppliers")

    search_supplier = st.text_input(
        "🔍 Search Supplier",
        placeholder="Enter supplier name..."
    )

    conn = get_connection()

    try:

        if search_supplier.strip():

            suppliers = pd.read_sql_query(
                """
                SELECT
                    supplier_id AS 'Supplier ID',
                    supplier_name AS 'Supplier Name',
                    contact_person AS 'Contact Person',
                    phone AS 'Phone Number',
                    email AS 'Email'
                FROM suppliers
                WHERE supplier_name LIKE ?
                ORDER BY supplier_name
                """,
                conn,
                params=(f"%{search_supplier.strip()}%",)
            )

        else:

            suppliers = pd.read_sql_query(
                """
                SELECT
                    supplier_id AS 'Supplier ID',
                    supplier_name AS 'Supplier Name',
                    contact_person AS 'Contact Person',
                    phone AS 'Phone Number',
                    email AS 'Email'
                FROM suppliers
                ORDER BY supplier_name
                """,
                conn
            )

    finally:

        conn.close()

    st.metric(
        "Total Registered Suppliers",
        len(suppliers)
    )

    if suppliers.empty:

        st.info("No suppliers registered yet.")

    else:

        st.dataframe(
            suppliers,
            use_container_width=True,
            hide_index=True
        )

    # Edit or delete an existing supplier
    st.divider()
    st.subheader("✏️ Edit / Delete Supplier")

    conn = get_connection()
    try:
        supplier_records = conn.execute("""
            SELECT supplier_id, supplier_name, contact_person, phone, email
            FROM suppliers
            ORDER BY supplier_name
        """).fetchall()
    finally:
        conn.close()

    if supplier_records:
        supplier_labels = {
            f"{record[1]} - ID {record[0]}": record[0]
            for record in supplier_records
        }
        selected_supplier_label = st.selectbox(
            "Select supplier to manage",
            list(supplier_labels.keys()),
            key="manage_supplier_select"
        )
        selected_supplier_id = supplier_labels[selected_supplier_label]
        selected_supplier_record = next(
            record for record in supplier_records
            if record[0] == selected_supplier_id
        )

        with st.expander("Edit supplier details"):
            with st.form("edit_supplier_form"):
                edit_supplier_name = st.text_input(
                    "Supplier Name",
                    value=selected_supplier_record[1],
                    key=f"edit_supplier_name_{selected_supplier_id}"
                )
                edit_contact_person = st.text_input(
                    "Contact Person",
                    value=selected_supplier_record[2] or "",
                    key=f"edit_supplier_contact_{selected_supplier_id}"
                )
                supplier_col1, supplier_col2 = st.columns(2)
                with supplier_col1:
                    edit_phone = st.text_input(
                        "Phone Number",
                        value=selected_supplier_record[3] or "",
                        key=f"edit_supplier_phone_{selected_supplier_id}"
                    )
                with supplier_col2:
                    edit_email = st.text_input(
                        "Email Address",
                        value=selected_supplier_record[4] or "",
                        key=f"edit_supplier_email_{selected_supplier_id}"
                    )

                save_supplier_changes = st.form_submit_button(
                    "Save Supplier Changes",
                    use_container_width=True
                )

                if save_supplier_changes:
                    if not edit_supplier_name.strip():
                        st.error("Supplier name cannot be empty.")
                    else:
                        conn = get_connection()
                        try:
                            duplicate = conn.execute("""
                                SELECT supplier_id FROM suppliers
                                WHERE LOWER(supplier_name) = LOWER(?)
                                  AND supplier_id != ?
                            """, (
                                edit_supplier_name.strip(),
                                selected_supplier_id
                            )).fetchone()

                            if duplicate:
                                st.error("Another supplier with this name already exists.")
                            else:
                                conn.execute("""
                                    UPDATE suppliers
                                    SET supplier_name = ?, contact_person = ?,
                                        phone = ?, email = ?
                                    WHERE supplier_id = ?
                                """, (
                                    edit_supplier_name.strip(),
                                    edit_contact_person.strip(),
                                    edit_phone.strip(),
                                    edit_email.strip(),
                                    selected_supplier_id
                                ))
                                conn.commit()
                                st.success("Supplier details updated successfully.")
                                st.rerun()
                        finally:
                            conn.close()

        with st.expander("Delete supplier"):
            st.warning("A supplier can only be deleted if no stock batches refer to it.")
            confirm_supplier_delete = st.checkbox(
                "I confirm that I want to delete this supplier.",
                key=f"confirm_supplier_delete_{selected_supplier_id}"
            )
            if st.button(
                "Delete Selected Supplier",
                disabled=not confirm_supplier_delete,
                key=f"delete_supplier_{selected_supplier_id}"
            ):
                conn = get_connection()
                try:
                    linked_batches = conn.execute(
                        "SELECT COUNT(*) FROM batches WHERE supplier_id = ?",
                        (selected_supplier_id,)
                    ).fetchone()[0]
                    if linked_batches:
                        st.error(
                            f"Cannot delete this supplier because {linked_batches} stock batch(es) are linked to it. "
                            "Keep the supplier record to protect inventory history."
                        )
                    else:
                        conn.execute(
                            "DELETE FROM suppliers WHERE supplier_id = ?",
                            (selected_supplier_id,)
                        )
                        conn.commit()
                        st.success("Supplier deleted successfully.")
                        st.rerun()
                finally:
                    conn.close()
    else:
        st.info("There are no supplier records to edit or delete.")


# Stock Management page
elif page == "Stock Management":

    st.title("📦 Stock Management")

    st.write(
        "Manage medicine stock-in, stock-out and batches."
    )

    st.divider()

    # Retrieve medicines and suppliers
    conn = get_connection()

    try:
        medicines = conn.execute("""
            SELECT medicine_id, medicine_name, dosage, unit
            FROM medicines
            ORDER BY medicine_name
        """).fetchall()

        suppliers = conn.execute("""
            SELECT supplier_id, supplier_name
            FROM suppliers
            ORDER BY supplier_name
        """).fetchall()

    finally:
        conn.close()

    medicine_options = {
        f"{m[1]} ({m[2] or 'No dosage'}) - ID {m[0]}": m[0]
        for m in medicines
    }

    supplier_options = {
        f"{s[1]} - ID {s[0]}": s[0]
        for s in suppliers
    }

    stock_in_tab, stock_out_tab, overview_tab = st.tabs(
        ["📥 Stock In", "📤 Stock Out", "📋 Current Stock"]
    )

    # --------------------------------
    # STOCK IN
    # --------------------------------

    with stock_in_tab:

        st.subheader("📥 Receive New Stock")

        if not medicines:

            st.warning("Please register medicines first.")

        elif not suppliers:

            st.warning("Please register suppliers first.")

        else:

            with st.form("stock_in_form"):

                selected_medicine = st.selectbox(
                    "Select Medicine",
                    list(medicine_options.keys())
                )

                selected_supplier = st.selectbox(
                    "Select Supplier",
                    list(supplier_options.keys())
                )

                batch_number = st.text_input(
                    "Batch Number",
                    placeholder="e.g. PARA2026001"
                )

                col1, col2 = st.columns(2)

                with col1:

                    quantity = st.number_input(
                        "Quantity Received",
                        min_value=1,
                        value=100,
                        step=1
                    )

                    received_date = st.date_input(
                        "Received Date",
                        value=date.today()
                    )

                with col2:

                    expiry_date = st.date_input(
                        "Expiry Date",
                        value=date.today()
                    )

                notes = st.text_input(
                    "Notes (Optional)"
                )

                submit_stock_in = st.form_submit_button(
                    "Save Stock In",
                    use_container_width=True
                )

                if submit_stock_in:

                    if not batch_number.strip():

                        st.error("Please enter a batch number.")

                    elif expiry_date <= received_date:

                        st.error(
                            "Expiry date must be later than received date."
                        )

                    else:

                        conn = get_connection()

                        try:

                            medicine_id = medicine_options[
                                selected_medicine
                            ]

                            supplier_id = supplier_options[
                                selected_supplier
                            ]

                            existing = conn.execute(
                                """
                                SELECT batch_id, expiry_date, supplier_id
                                FROM batches
                                WHERE medicine_id = ?
                                AND batch_number = ?
                                """,
                                (
                                    medicine_id,
                                    batch_number.strip()
                                )
                            ).fetchone()

                            if existing and (
                                existing[1] != expiry_date.isoformat()
                                or existing[2] != supplier_id
                            ):

                                st.error(
                                    "This batch number already exists "
                                    "with different expiry or supplier details."
                                )

                            else:

                                if existing:

                                    batch_id = existing[0]

                                    conn.execute(
                                        """
                                        UPDATE batches
                                        SET quantity = quantity + ?,
                                            received_date = ?
                                        WHERE batch_id = ?
                                        """,
                                        (
                                            quantity,
                                            received_date.isoformat(),
                                            batch_id
                                        )
                                    )

                                else:

                                    cursor = conn.execute(
                                        """
                                        INSERT INTO batches (
                                            medicine_id,
                                            supplier_id,
                                            batch_number,
                                            quantity,
                                            expiry_date,
                                            received_date
                                        )
                                        VALUES (?, ?, ?, ?, ?, ?)
                                        """,
                                        (
                                            medicine_id,
                                            supplier_id,
                                            batch_number.strip(),
                                            quantity,
                                            expiry_date.isoformat(),
                                            received_date.isoformat()
                                        )
                                    )

                                    batch_id = cursor.lastrowid

                                conn.execute(
                                    """
                                    INSERT INTO stock_transactions (
                                        batch_id,
                                        transaction_type,
                                        quantity,
                                        transaction_date,
                                        notes
                                    )
                                    VALUES (?, 'IN', ?, ?, ?)
                                    """,
                                    (
                                        batch_id,
                                        quantity,
                                        received_date.isoformat(),
                                        notes.strip()
                                    )
                                )

                                conn.commit()

                                st.success(
                                    f"Successfully received {quantity} units!"
                                )

                        finally:

                            conn.close()

    # --------------------------------
    # STOCK OUT
    # --------------------------------

    with stock_out_tab:

        st.subheader("📤 Issue / Remove Stock")

        conn = get_connection()

        try:

            available_batches = conn.execute(
                """
                SELECT
                    b.batch_id,
                    m.medicine_name,
                    b.batch_number,
                    b.expiry_date,
                    b.quantity
                FROM batches b
                JOIN medicines m
                    ON b.medicine_id = m.medicine_id
                WHERE b.quantity > 0
                AND date(b.expiry_date) >= date('now')
                ORDER BY b.expiry_date
                """
            ).fetchall()

        finally:

            conn.close()

        batch_options = {
            f"{b[1]} | Batch: {b[2]} | Expiry: {b[3]} | Available: {b[4]}": b[0]
            for b in available_batches
        }

        if not batch_options:

            st.info("No eligible stock is currently available.")

        else:

            with st.form("stock_out_form"):

                selected_batch = st.selectbox(
                    "Select Medicine Batch",
                    list(batch_options.keys())
                )

                batch_id = batch_options[selected_batch]

                available_quantity = next(
                    b[4] for b in available_batches
                    if b[0] == batch_id
                )

                st.info(
                    f"Available quantity: {available_quantity}"
                )

                quantity_out = st.number_input(
                    "Quantity to Remove",
                    min_value=1,
                    max_value=available_quantity,
                    value=1,
                    step=1
                )

                notes_out = st.text_input(
                    "Reason / Notes",
                    placeholder="e.g. Medicine issued"
                )

                submit_stock_out = st.form_submit_button(
                    "Confirm Stock Out",
                    use_container_width=True
                )

                if submit_stock_out:

                    conn = get_connection()

                    try:

                        current = conn.execute(
                            """
                            SELECT quantity
                            FROM batches
                            WHERE batch_id = ?
                            """,
                            (batch_id,)
                        ).fetchone()

                        if current is None:

                            st.error("Batch record not found.")

                        elif quantity_out > current[0]:

                            st.error("Insufficient stock available.")

                        else:

                            conn.execute(
                                """
                                UPDATE batches
                                SET quantity = quantity - ?
                                WHERE batch_id = ?
                                """,
                                (quantity_out, batch_id)
                            )

                            conn.execute(
                                """
                                INSERT INTO stock_transactions (
                                    batch_id,
                                    transaction_type,
                                    quantity,
                                    transaction_date,
                                    notes
                                )
                                VALUES (?, 'OUT', ?, ?, ?)
                                """,
                                (
                                    batch_id,
                                    quantity_out,
                                    date.today().isoformat(),
                                    notes_out.strip()
                                )
                            )

                            conn.commit()

                            st.success(
                                f"Successfully removed {quantity_out} units!"
                            )

                    finally:

                        conn.close()

   # --------------------------------
    # CURRENT STOCK
    # --------------------------------

    with overview_tab:

        st.subheader("📋 Current Stock Overview")

        conn = get_connection()

        try:

            stock_data = pd.read_sql_query(
                """
                SELECT
                    m.medicine_name AS 'Medicine',
                    m.dosage AS 'Dosage',
                    b.batch_number AS 'Batch Number',
                    s.supplier_name AS 'Supplier',
                    b.quantity AS 'Quantity',
                    m.unit AS 'Unit',
                    b.expiry_date AS 'Expiry Date'
                FROM batches b
                JOIN medicines m
                    ON b.medicine_id = m.medicine_id
                JOIN suppliers s
                    ON b.supplier_id = s.supplier_id
                ORDER BY b.expiry_date
                """,
                conn
            )

            batch_records = conn.execute(
                """
                SELECT
                    b.batch_id,
                    m.medicine_name,
                    b.batch_number,
                    b.expiry_date,
                    b.received_date
                FROM batches b
                JOIN medicines m
                    ON b.medicine_id = m.medicine_id
                ORDER BY m.medicine_name
                """
            ).fetchall()

        finally:

            conn.close()

        if stock_data.empty:

            st.info("No stock received yet.")

        else:

            st.dataframe(
                stock_data,
                use_container_width=True,
                hide_index=True
            )

            st.divider()

            # Edit expiry date
            st.subheader("✏️ Edit Batch Expiry Date")

            batch_options = {
                f"{b[1]} | Batch {b[2]} | ID {b[0]}": b[0]
                for b in batch_records
            }

            selected_label = st.selectbox(
                "Select Batch to Edit",
                list(batch_options.keys())
            )

            selected_id = batch_options[selected_label]

            selected_batch = next(
                b for b in batch_records
                if b[0] == selected_id
            )

            new_expiry = st.date_input(
                "New Expiry Date",
                value=date.fromisoformat(selected_batch[3]),
                key=f"expiry_edit_{selected_id}"
            )

            if st.button("Update Expiry Date"):

                received = date.fromisoformat(selected_batch[4])

                if new_expiry <= received:

                    st.error(
                        "Expiry date must be later than received date."
                    )

                elif new_expiry == date.fromisoformat(selected_batch[3]):

                    st.info("No changes were made.")

                else:

                    conn = get_connection()

                    try:

                        conn.execute(
                            """
                            UPDATE batches
                            SET expiry_date = ?
                            WHERE batch_id = ?
                            """,
                            (
                                new_expiry.isoformat(),
                                selected_id
                            )
                        )

                        conn.commit()

                    finally:

                        conn.close()

                    st.success(
                        "Batch expiry date updated successfully!"
                    )

                    st.rerun()

    

            # Edit batch details and safely delete batches
            st.divider()
            st.subheader("✏️ Edit / Delete Batch")

            conn = get_connection()
            try:
                editable_batches = conn.execute("""
                    SELECT b.batch_id, b.medicine_id, b.supplier_id,
                           b.batch_number, b.quantity, b.expiry_date,
                           b.received_date, m.medicine_name
                    FROM batches b
                    JOIN medicines m ON b.medicine_id = m.medicine_id
                    ORDER BY m.medicine_name, b.batch_number
                """).fetchall()
                supplier_records_for_batch = conn.execute("""
                    SELECT supplier_id, supplier_name
                    FROM suppliers ORDER BY supplier_name
                """).fetchall()
            finally:
                conn.close()

            if editable_batches:
                editable_batch_labels = {
                    f"{record[7]} | Batch {record[3]} | ID {record[0]}": record[0]
                    for record in editable_batches
                }
                selected_batch_label = st.selectbox(
                    "Select batch to manage",
                    list(editable_batch_labels.keys()),
                    key="manage_batch_select"
                )
                selected_batch_id = editable_batch_labels[selected_batch_label]
                selected_batch_record = next(
                    record for record in editable_batches
                    if record[0] == selected_batch_id
                )
                supplier_id_options = {
                    f"{supplier[1]} - ID {supplier[0]}": supplier[0]
                    for supplier in supplier_records_for_batch
                }
                current_supplier_label = next(
                    label for label, supplier_id in supplier_id_options.items()
                    if supplier_id == selected_batch_record[2]
                )

                with st.expander("Edit batch details"):
                    with st.form("edit_batch_form"):
                        edit_batch_number = st.text_input(
                            "Batch Number",
                            value=selected_batch_record[3],
                            key=f"edit_batch_number_{selected_batch_id}"
                        )
                        edit_batch_supplier_label = st.selectbox(
                            "Supplier",
                            list(supplier_id_options.keys()),
                            index=list(supplier_id_options.keys()).index(current_supplier_label),
                            key=f"edit_batch_supplier_{selected_batch_id}"
                        )
                        edit_batch_expiry = st.date_input(
                            "Expiry Date",
                            value=date.fromisoformat(selected_batch_record[5]),
                            key=f"edit_batch_expiry_{selected_batch_id}"
                        )
                        save_batch_changes = st.form_submit_button(
                            "Save Batch Changes",
                            use_container_width=True
                        )

                        if save_batch_changes:
                            if not edit_batch_number.strip():
                                st.error("Batch number cannot be empty.")
                            elif edit_batch_expiry <= date.fromisoformat(selected_batch_record[6]):
                                st.error("Expiry date must be later than received date.")
                            else:
                                conn = get_connection()
                                try:
                                    duplicate_batch = conn.execute("""
                                        SELECT batch_id FROM batches
                                        WHERE medicine_id = ? AND batch_number = ?
                                          AND batch_id != ?
                                    """, (
                                        selected_batch_record[1],
                                        edit_batch_number.strip(),
                                        selected_batch_id
                                    )).fetchone()

                                    if duplicate_batch:
                                        st.error("This batch number already exists for this medicine.")
                                    else:
                                        conn.execute("""
                                            UPDATE batches
                                            SET batch_number = ?, supplier_id = ?, expiry_date = ?
                                            WHERE batch_id = ?
                                        """, (
                                            edit_batch_number.strip(),
                                            supplier_id_options[edit_batch_supplier_label],
                                            edit_batch_expiry.isoformat(),
                                            selected_batch_id
                                        ))
                                        conn.commit()
                                        st.success("Batch details updated successfully.")
                                        st.rerun()
                                finally:
                                    conn.close()

                with st.expander("Delete batch"):
                    st.warning(
                        "Deleting a batch is allowed only when it has no transaction history. "
                        "This protects the stock movement audit trail."
                    )
                    confirm_batch_delete = st.checkbox(
                        "I confirm that I want to delete this batch.",
                        key=f"confirm_batch_delete_{selected_batch_id}"
                    )
                    if st.button(
                        "Delete Selected Batch",
                        disabled=not confirm_batch_delete,
                        key=f"delete_batch_{selected_batch_id}"
                    ):
                        conn = get_connection()
                        try:
                            transaction_count = conn.execute(
                                "SELECT COUNT(*) FROM stock_transactions WHERE batch_id = ?",
                                (selected_batch_id,)
                            ).fetchone()[0]
                            if transaction_count:
                                st.error(
                                    f"Cannot delete this batch because it has {transaction_count} "
                                    "stock transaction(s). Keep it to preserve transaction history."
                                )
                            else:
                                conn.execute(
                                    "DELETE FROM batches WHERE batch_id = ?",
                                    (selected_batch_id,)
                                )
                                conn.commit()
                                st.success("Batch deleted successfully.")
                                st.rerun()
                        finally:
                            conn.close()
            else:
                st.info("There are no stock batches to edit or delete.")

# Expiry Monitoring page
elif page == "Expiry Monitoring":

    st.title("📅 Expiry Monitoring")

    st.write(
        "Monitor medicine expiry dates and identify "
        "batches requiring attention."
    )

    st.divider()

    conn = get_connection()

    try:

        expiry_data = pd.read_sql_query(
            """
            SELECT
                m.medicine_name AS 'Medicine',
                m.dosage AS 'Dosage',
                b.batch_number AS 'Batch Number',
                s.supplier_name AS 'Supplier',
                b.quantity AS 'Quantity',
                m.unit AS 'Unit',
                b.expiry_date AS 'Expiry Date',
                CAST(
                    julianday(date(b.expiry_date)) - julianday(date('now'))
                    AS INTEGER
                ) AS 'Days Remaining',

                CASE
                    WHEN date(b.expiry_date) < date('now')
                        THEN 'Expired'

                    WHEN date(b.expiry_date)
                        <= date('now', '+90 days')
                        THEN 'Expiring Soon'

                    ELSE 'Safe'
                END AS 'Status'

            FROM batches b

            JOIN medicines m
                ON b.medicine_id = m.medicine_id

            JOIN suppliers s
                ON b.supplier_id = s.supplier_id

            WHERE b.quantity > 0

            ORDER BY date(b.expiry_date) ASC
            """,
            conn
        )

    finally:

        conn.close()

    # Calculate expiry statistics

    expired_count = int(
        (expiry_data["Status"] == "Expired").sum()
    )

    expiring_count = int(
        (expiry_data["Status"] == "Expiring Soon").sum()
    )

    safe_count = int(
        (expiry_data["Status"] == "Safe").sum()
    )

    # Summary cards

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Expired Batches",
        expired_count
    )

    col2.metric(
        "Expiring Within 90 Days",
        expiring_count
    )

    col3.metric(
        "Safe Batches",
        safe_count
    )

    st.divider()

    # Expiry alerts

    st.subheader("⚠️ Expiry Alerts")

    if expired_count > 0:

        st.error(
            f"{expired_count} batch(es) have expired. "
            "Remove them from available stock and follow "
            "the appropriate pharmacy disposal procedure."
        )

    if expiring_count > 0:

        st.warning(
            f"{expiring_count} batch(es) will expire "
            "within the next 90 days."
        )

    if expired_count == 0 and expiring_count == 0:

        st.success(
            "No expired or soon-to-expire batches detected."
        )

    st.divider()

    # Batch expiry records

    st.subheader("📋 Medicine Expiry Records")

    status_filter = st.selectbox(
        "Filter by Expiry Status",
        [
            "All",
            "Expired",
            "Expiring Soon",
            "Safe"
        ]
    )

    if status_filter != "All":

        filtered_data = expiry_data[
            expiry_data["Status"] == status_filter
        ]

    else:

        filtered_data = expiry_data

    if filtered_data.empty:

        st.info(
            "No medicine batches found in this category."
        )

    else:

        st.dataframe(
            filtered_data,
            use_container_width=True,
            hide_index=True
        )

    st.caption(
        "Expiry monitoring includes batches with remaining "
        "stock. Expiring Soon means expiry within 90 days. "
        "Days Remaining: negative = expired, zero = expires today, "
        "positive = days until expiry."
    )
# Reports & Analytics page
elif page == "Reports":

    st.title("📊 Reports & Analytics")
    st.write(
        "Review inventory value, compare stock movements, "
        "and filter transaction records."
    )

    conn = get_connection()

    try:
        summary = conn.execute("""
            SELECT
                COUNT(DISTINCT m.medicine_id),
                COALESCE(SUM(b.quantity), 0),
                COALESCE(SUM(b.quantity * m.unit_price), 0)
            FROM medicines m
            LEFT JOIN batches b
                ON m.medicine_id = b.medicine_id
        """).fetchone()

        transaction_count = conn.execute(
            "SELECT COUNT(*) FROM stock_transactions"
        ).fetchone()[0]

        category_data = pd.read_sql_query("""
            SELECT
                m.category AS Category,
                COALESCE(SUM(b.quantity), 0) AS Quantity
            FROM medicines m
            LEFT JOIN batches b
                ON m.medicine_id = b.medicine_id
            GROUP BY m.category
            ORDER BY Quantity DESC
        """, conn)

        inventory_data = pd.read_sql_query("""
            SELECT
                m.medicine_id AS 'Medicine ID',
                m.medicine_name AS 'Medicine',
                m.category AS 'Category',
                m.dosage AS 'Dosage',
                COALESCE(SUM(b.quantity), 0) AS 'Current Stock',
                m.unit AS 'Unit',
                m.reorder_level AS 'Reorder Level',
                m.unit_price AS 'Unit Price (RM)',
                ROUND(
                    COALESCE(SUM(b.quantity), 0) * m.unit_price,
                    2
                ) AS 'Estimated Stock Value (RM)',
                CASE
                    WHEN COALESCE(SUM(b.quantity), 0) = 0
                        THEN 'Out of Stock'
                    WHEN COALESCE(SUM(b.quantity), 0) <= m.reorder_level
                        THEN 'Low Stock'
                    ELSE 'In Stock'
                END AS 'Stock Status'
            FROM medicines m
            LEFT JOIN batches b
                ON m.medicine_id = b.medicine_id
            GROUP BY
                m.medicine_id,
                m.medicine_name,
                m.category,
                m.dosage,
                m.unit,
                m.reorder_level,
                m.unit_price
            ORDER BY m.medicine_name
        """, conn)

        transaction_data = pd.read_sql_query("""
            SELECT
                t.transaction_id AS 'Transaction ID',
                t.transaction_date AS 'Date',
                m.medicine_name AS 'Medicine',
                b.batch_number AS 'Batch Number',
                t.transaction_type AS 'Transaction Type',
                t.quantity AS 'Quantity',
                t.notes AS 'Notes'
            FROM stock_transactions t
            JOIN batches b
                ON t.batch_id = b.batch_id
            JOIN medicines m
                ON b.medicine_id = m.medicine_id
            ORDER BY t.transaction_id DESC
        """, conn)

    finally:
        conn.close()

    # Overall inventory summary
    st.subheader("📌 Overall Inventory Summary")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Medicines", f"{int(summary[0]):,}")
    col2.metric("Total Stock", f"{int(summary[1]):,}")
    col3.metric(
        "Estimated Inventory Value",
        f"RM {float(summary[2]):,.2f}"
    )
    col4.metric("All-Time Transactions", f"{transaction_count:,}")

    st.divider()

    # Transaction filters
    st.subheader("🔎 Filter Stock Transactions")

    medicine_options = ["All medicines"]
    if not transaction_data.empty:
        medicine_options += sorted(
            transaction_data["Medicine"].dropna().unique().tolist()
        )

    filter_col1, filter_col2, filter_col3 = st.columns(3)

    with filter_col1:
        selected_medicine = st.selectbox(
            "Medicine",
            medicine_options,
            key="reports_medicine_filter"
        )

    with filter_col2:
        selected_type = st.selectbox(
            "Transaction Type",
            ["All", "IN", "OUT"],
            key="reports_type_filter"
        )

    with filter_col3:
        date_mode = st.selectbox(
            "Date Range",
            ["All time", "Last 30 days", "Last 90 days", "Custom range"],
            key="reports_date_mode"
        )

    filtered_transactions = transaction_data.copy()

    if not filtered_transactions.empty:
        filtered_transactions["_Parsed Date"] = pd.to_datetime(
            filtered_transactions["Date"],
            errors="coerce"
        ).dt.date

        if selected_medicine != "All medicines":
            filtered_transactions = filtered_transactions[
                filtered_transactions["Medicine"] == selected_medicine
            ]

        if selected_type != "All":
            filtered_transactions = filtered_transactions[
                filtered_transactions["Transaction Type"] == selected_type
            ]

        if date_mode == "Last 30 days":
            cutoff = date.today() - pd.Timedelta(days=30)
            filtered_transactions = filtered_transactions[
                filtered_transactions["_Parsed Date"] >= cutoff
            ]

        elif date_mode == "Last 90 days":
            cutoff = date.today() - pd.Timedelta(days=90)
            filtered_transactions = filtered_transactions[
                filtered_transactions["_Parsed Date"] >= cutoff
            ]

        elif date_mode == "Custom range":
            valid_dates = pd.to_datetime(
                transaction_data["Date"],
                errors="coerce"
            ).dropna()

            if not valid_dates.empty:
                default_start = valid_dates.min().date()
                default_end = valid_dates.max().date()
            else:
                default_start = date.today()
                default_end = date.today()

            chosen_dates = st.date_input(
                "Choose start and end dates",
                value=(default_start, default_end),
                key="reports_custom_date"
            )

            if isinstance(chosen_dates, (tuple, list)) and len(chosen_dates) == 2:
                start_date, end_date = chosen_dates
                if start_date > end_date:
                    st.warning("The start date must be before the end date.")
                    filtered_transactions = filtered_transactions.iloc[0:0]
                else:
                    filtered_transactions = filtered_transactions[
                        (filtered_transactions["_Parsed Date"] >= start_date)
                        & (filtered_transactions["_Parsed Date"] <= end_date)
                    ]
            elif isinstance(chosen_dates, date):
                filtered_transactions = filtered_transactions[
                    filtered_transactions["_Parsed Date"] == chosen_dates
                ]

    else:
        filtered_transactions["_Parsed Date"] = pd.Series(dtype="object")

    # Movement summary for the selected filters
    stock_in_total = int(
        filtered_transactions.loc[
            filtered_transactions["Transaction Type"] == "IN", "Quantity"
        ].sum()
    )
    stock_out_total = int(
        filtered_transactions.loc[
            filtered_transactions["Transaction Type"] == "OUT", "Quantity"
        ].sum()
    )
    net_movement = stock_in_total - stock_out_total

    st.subheader("📦 Stock Movement Summary")
    move_col1, move_col2, move_col3, move_col4 = st.columns(4)
    move_col1.metric("Stock In", f"{stock_in_total:,}")
    move_col2.metric("Stock Out", f"{stock_out_total:,}")
    move_col3.metric("Net Movement", f"{net_movement:+,}")
    move_col4.metric(
        "Filtered Transactions",
        f"{len(filtered_transactions):,}"
    )

    st.caption(
        "These figures reflect the selected medicine, transaction type "
        "and date filters. Overall inventory figures above show all records."
    )

    st.divider()

    # Category chart
    st.subheader("📊 Current Stock by Medicine Category")

    if category_data.empty:
        st.info("No medicine category data available.")
    else:
        category_chart = category_data.set_index("Category")
        st.bar_chart(
            category_chart["Quantity"],
            y_label="Quantity",
            x_label="Medicine Category",
            height=300
        )

    st.divider()

    # Improved stock movement charts
    st.subheader("📈 Stock Movement Analysis")
    st.caption(
        "Compare quantities received by the pharmacy (Stock In) "
        "with quantities issued (Stock Out) over time."
    )

    if filtered_transactions.empty:
        st.info(
            "No transactions match the selected filters. "
            "Try changing the medicine, transaction type or date range."
        )
    else:
        movement_source = filtered_transactions.copy()
        movement_source["Movement Date"] = pd.to_datetime(
            movement_source["_Parsed Date"]
        )

        movement_data = movement_source.pivot_table(
            index="Movement Date",
            columns="Transaction Type",
            values="Quantity",
            aggfunc="sum",
            fill_value=0
        ).sort_index()

        for transaction_type in ["IN", "OUT"]:
            if transaction_type not in movement_data.columns:
                movement_data[transaction_type] = 0

        movement_data = movement_data.rename(
            columns={"IN": "Stock In", "OUT": "Stock Out"}
        )

        chart_col1, chart_col2 = st.columns(2)

        with chart_col1:
            st.markdown("**Stock In by Date**")
            st.bar_chart(
                movement_data[["Stock In"]],
                y_label="Quantity received",
                x_label="Transaction date",
                height=300
            )

        with chart_col2:
            st.markdown("**Stock Out by Date**")
            st.bar_chart(
                movement_data[["Stock Out"]],
                y_label="Quantity issued",
                x_label="Transaction date",
                height=300
            )

        with st.expander("View daily movement data"):
            daily_movement = movement_data.copy()
            daily_movement.index.name = "Date"
            st.dataframe(
                daily_movement.reset_index(),
                use_container_width=True,
                hide_index=True
            )

    st.divider()

    # Search and filter inventory
    st.subheader("📋 Inventory Report")

    inventory_filter_col1, inventory_filter_col2 = st.columns(2)

    with inventory_filter_col1:
        medicine_search = st.text_input(
            "Search medicine",
            placeholder="Type a medicine name..."
        )

    with inventory_filter_col2:
        category_options = ["All categories"]
        if not inventory_data.empty:
            category_options += sorted(
                inventory_data["Category"].dropna().unique().tolist()
            )

        selected_category = st.selectbox(
            "Filter by category",
            category_options
        )

    filtered_inventory = inventory_data.copy()

    if medicine_search:
        filtered_inventory = filtered_inventory[
            filtered_inventory["Medicine"].str.contains(
                medicine_search,
                case=False,
                na=False
            )
        ]

    if selected_category != "All categories":
        filtered_inventory = filtered_inventory[
            filtered_inventory["Category"] == selected_category
        ]

    if filtered_inventory.empty:
        st.info("No medicines match your inventory search.")
    else:
        st.dataframe(
            filtered_inventory,
            use_container_width=True,
            hide_index=True
        )

    st.divider()

    # Filtered transaction history
    st.subheader("🧾 Stock Transaction History")

    display_transactions = filtered_transactions.drop(
        columns=["_Parsed Date"],
        errors="ignore"
    )

    if display_transactions.empty:
        st.info("No transactions match the selected filters.")
    else:
        st.dataframe(
            display_transactions,
            use_container_width=True,
            hide_index=True
        )

    # Download filtered reports
    st.divider()
    st.subheader("📥 Download Reports")

    download_col1, download_col2 = st.columns(2)

    with download_col1:
        st.download_button(
            "Download Inventory CSV",
            data=filtered_inventory.to_csv(index=False).encode("utf-8"),
            file_name="pharmatrack_inventory_report.csv",
            mime="text/csv",
            use_container_width=True
        )

    with download_col2:
        st.download_button(
            "Download Filtered Transactions CSV",
            data=display_transactions.to_csv(index=False).encode("utf-8"),
            file_name="pharmatrack_filtered_transactions.csv",
            mime="text/csv",
            use_container_width=True
        )


# Fallback page
else:

    st.title(page)

    st.info("This module is not available yet.") 
    



