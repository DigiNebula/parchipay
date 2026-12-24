
import re
import uuid
import urllib.parse
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime

import streamlit as st
from supabase import create_client


# =====================================================
# PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="ParchiPay by DigiNebula — WhatsApp Bill & Fee Receipt Maker",
    page_icon="ParchiPay Web Icon.png",
    layout="centered"
)

CENT = Decimal("0.01")

GST_RATES = [0, 5, 12, 18, 28]

STATES = {
    "Andhra Pradesh": "37",
    "Arunachal Pradesh": "12",
    "Assam": "18",
    "Bihar": "10",
    "Chhattisgarh": "22",
    "Goa": "30",
    "Gujarat": "24",
    "Haryana": "06",
    "Himachal Pradesh": "02",
    "Jharkhand": "20",
    "Karnataka": "29",
    "Kerala": "32",
    "Madhya Pradesh": "23",
    "Maharashtra": "27",
    "Manipur": "14",
    "Meghalaya": "17",
    "Mizoram": "15",
    "Nagaland": "13",
    "Odisha": "21",
    "Punjab": "03",
    "Rajasthan": "08",
    "Sikkim": "11",
    "Tamil Nadu": "33",
    "Telangana": "36",
    "Tripura": "16",
    "Uttar Pradesh": "09",
    "Uttarakhand": "05",
    "West Bengal": "19",
    "Andaman and Nicobar Islands": "35",
    "Chandigarh": "04",
    "Dadra and Nagar Haveli and Daman and Diu": "26",
    "Delhi": "07",
    "Jammu and Kashmir": "01",
    "Ladakh": "38",
    "Lakshadweep": "31",
    "Puducherry": "34"
}


# =====================================================
# SUPABASE CONNECTION
# =====================================================

@st.cache_resource
def init_supabase():

    try:
        return create_client(
            st.secrets["SUPABASE_URL"],
            st.secrets["SUPABASE_KEY"]
        )

    except Exception:
        return None


supabase = init_supabase()


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def money(value):
    return Decimal(str(value)).quantize(
        CENT,
        rounding=ROUND_HALF_UP
    )


def rupees(value):
    return f"₹{money(value):,.2f}"


def calculate_gst(amount, rate, inclusive):

    amount = money(amount)
    rate = Decimal(str(rate))

    if inclusive:

        base = money(
            amount / (Decimal("1") + rate / Decimal("100"))
        )

        tax = amount - base
        total = amount

    else:

        base = amount

        tax = money(
            base * rate / Decimal("100")
        )

        total = base + tax

    cgst = money(tax / Decimal("2"))
    sgst = tax - cgst

    return {
        "base": base,
        "tax": tax,
        "total": total,
        "cgst": cgst,
        "sgst": sgst,
        "igst": tax
    }


def validate_gstin(gstin, state_code):

    gstin = gstin.strip().upper()

    pattern = (
        r"^[0-9]{2}[A-Z]{5}[0-9]{4}"
        r"[A-Z][1-9A-Z]Z[0-9A-Z]$"
    )

    if not re.fullmatch(pattern, gstin):
        return False, "GSTIN must contain 15 valid-format characters."

    if gstin[:2] != state_code:
        return False, (
            "GSTIN state code does not match the selected "
            "business state."
        )

    return True, ""


def get_phone(number):

    digits = "".join(
        ch for ch in number if ch.isdigit()
    )

    if len(digits) == 10:
        return "91" + digits

    if len(digits) == 12 and digits.startswith("91"):
        return digits

    return ""


def add_tax_breakup(lines, result, rate, same_state):

    if same_state:

        half_rate = Decimal(str(rate)) / Decimal("2")

        lines.append(
            f"CGST ({half_rate:g}%): {rupees(result['cgst'])}"
        )

        lines.append(
            f"SGST ({half_rate:g}%): {rupees(result['sgst'])}"
        )

    else:

        lines.append(
            f"IGST ({rate}%): {rupees(result['igst'])}"
        )


def add_gst_section(lines, title, result, rate, same_state):

    lines.append(f"\n*{title}*")

    lines.append(
        f"Taxable Value: {rupees(result['base'])}"
    )

    add_tax_breakup(
        lines,
        result,
        rate,
        same_state
    )

    lines.append(
        f"Total GST: {rupees(result['tax'])}"
    )


def get_invoice_id(mode_key):

    key = f"receipt_id_{mode_key}"

    if key not in st.session_state:
        st.session_state[key] = str(uuid.uuid4()).upper()

    return st.session_state[key]


# =====================================================
# HEADER
# =====================================================

st.image(
    "ParchiPay Web Icon.png",
    width=200
)

st.title("ParchiPay")

st.caption(
    "Instant WhatsApp bills & coaching fee receipts "
    "with UPI pay links — by DigiNebula."
)

st.divider()


# =====================================================
# RECEIPT TYPE
# =====================================================

mode = st.radio(
    "Select Receipt Type",
    [
        "🛒 Shop / Order Bill",
        "🎓 Coaching / Tuition Fee"
    ],
    horizontal=True
)

is_shop = mode == "🛒 Shop / Order Bill"

mode_key = "shop" if is_shop else "coaching"

receipt_id = get_invoice_id(mode_key)

today = datetime.now().strftime("%d %b %Y")

lines = []

gst_enabled = False
gst_valid = True
same_state = True
gst_rate = 0
gst_inclusive = False

pay_amount = Decimal("0.00")
paid_record = Decimal("0.00")
due_record = Decimal("0.00")

business_display = ""
person_display = ""
batch_period_display = ""
upi = ""
cust_phone = ""


# =====================================================
# SHOP / ORDER BILL
# =====================================================

if is_shop:

    st.subheader("Business Details")

    col1, col2 = st.columns(2)

    with col1:

        shop = st.text_input(
            "Shop / Business Name",
            placeholder="e.g. Sharma Kirana Store"
        )

        cust_name = st.text_input(
            "Customer Name (Optional)",
            placeholder="e.g. Rahul"
        )

    with col2:

        upi = st.text_input(
            "Your UPI ID (Optional)",
            placeholder="e.g. 9876543210@upi"
        )

        cust_phone = st.text_input(
            "Customer WhatsApp (10 digits)",
            placeholder="e.g. 9876543210"
        )

    business_display = shop.strip() or "My Store"
    person_display = cust_name.strip()

    # -------------------------------------------------
    # SHOP GST SETTINGS
    # -------------------------------------------------

    st.divider()
    st.subheader("GST Settings — Shop")

    gst_enabled = st.checkbox(
        "Enable GST for Shop Bills",
        key="shop_gst_enabled"
    )

    if gst_enabled:

        col1, col2 = st.columns(2)

        with col1:

            gstin = st.text_input(
                "Business GSTIN",
                placeholder="15-character GSTIN",
                key="shop_gstin"
            ).strip().upper()

            supplier_state = st.selectbox(
                "Business State",
                list(STATES.keys()),
                key="shop_supplier_state"
            )

        with col2:

            place_state = st.selectbox(
                "Place of Supply State",
                list(STATES.keys()),
                key="shop_place_state"
            )

            price_type = st.radio(
                "Product Price Type",
                [
                    "GST Exclusive",
                    "GST Inclusive"
                ],
                key="shop_price_type"
            )

        gst_inclusive = price_type == "GST Inclusive"

        same_state = supplier_state == place_state

        gst_valid, gst_error = validate_gstin(
            gstin,
            STATES[supplier_state]
        )

        if not gst_valid:
            st.error(gst_error)

        st.caption(
            "Select the legally applicable place of supply. "
            "For goods, this is generally determined by the "
            "location of delivery, subject to GST rules."
        )

    # -------------------------------------------------
    # SHOP ITEMS
    # -------------------------------------------------

    st.divider()
    st.subheader("Items")

    if "shop_rows" not in st.session_state:
        st.session_state.shop_rows = 1

    items = []

    for i in range(st.session_state.shop_rows):

        st.markdown(f"**Item {i + 1}**")

        c1, c2, c3 = st.columns([3, 1, 2])

        with c1:

            name = st.text_input(
                "Item Name",
                key=f"shop_name_{i}",
                placeholder="Product name"
            )

        with c2:

            qty = st.number_input(
                "Quantity",
                min_value=1,
                value=1,
                step=1,
                key=f"shop_qty_{i}"
            )

        with c3:

            price = st.number_input(
                "Unit Price (₹)",
                min_value=0.0,
                value=0.0,
                step=1.0,
                key=f"shop_price_{i}"
            )

        if gst_enabled:

            rate = st.selectbox(
                "GST Rate",
                GST_RATES,
                index=3,
                format_func=lambda x: f"{x}%",
                key=f"shop_rate_{i}"
            )

        else:

            rate = 0

        if name.strip():

            raw_amount = money(
                Decimal(str(price)) * Decimal(str(qty))
            )

            result = calculate_gst(
                raw_amount,
                rate,
                gst_inclusive
            ) if gst_enabled else {
                "base": raw_amount,
                "tax": Decimal("0.00"),
                "total": raw_amount,
                "cgst": Decimal("0.00"),
                "sgst": Decimal("0.00"),
                "igst": Decimal("0.00")
            }

            items.append({
                "name": name.strip(),
                "qty": qty,
                "price": money(price),
                "rate": rate,
                "result": result
            })

        st.divider()

    c1, c2 = st.columns(2)

    with c1:

        if st.button(
            "+ Add Another Item",
            use_container_width=True
        ):

            st.session_state.shop_rows += 1
            st.rerun()

    with c2:

        if st.button(
            "− Remove Last Item",
            disabled=st.session_state.shop_rows <= 1,
            use_container_width=True
        ):

            last = st.session_state.shop_rows - 1

            for prefix in [
                "shop_name_",
                "shop_qty_",
                "shop_price_",
                "shop_rate_"
            ]:

                st.session_state.pop(
                    f"{prefix}{last}",
                    None
                )

            st.session_state.shop_rows -= 1
            st.rerun()

    # -------------------------------------------------
    # SHOP TOTALS
    # -------------------------------------------------

    subtotal = sum(
        (item["result"]["base"] for item in items),
        Decimal("0.00")
    )

    total_gst = sum(
        (item["result"]["tax"] for item in items),
        Decimal("0.00")
    )

    grand_total = sum(
        (item["result"]["total"] for item in items),
        Decimal("0.00")
    )

    total_cgst = sum(
        (item["result"]["cgst"] for item in items),
        Decimal("0.00")
    )

    total_sgst = sum(
        (item["result"]["sgst"] for item in items),
        Decimal("0.00")
    )

    # -------------------------------------------------
    # SHOP GST SUMMARY
    # -------------------------------------------------

    st.subheader("Bill Summary")

    st.metric(
        "Taxable Subtotal",
        rupees(subtotal)
    )

    if gst_enabled:

        st.metric(
            "Total GST",
            rupees(total_gst)
        )

        if same_state:

            c1, c2 = st.columns(2)

            c1.metric("CGST", rupees(total_cgst))
            c2.metric("SGST", rupees(total_sgst))

        else:

            st.metric(
                "IGST",
                rupees(total_gst)
            )

    st.metric(
        "Grand Total",
        rupees(grand_total)
    )

    pay_amount = grand_total
    paid_record = grand_total
    due_record = Decimal("0.00")

    # -------------------------------------------------
    # SHOP RECEIPT TEXT
    # -------------------------------------------------

    lines = [
        f"*{business_display.upper()}*",
        f"Receipt No: {receipt_id}",
        f"Date: {today}"
    ]

    if gst_enabled:

        lines.extend([
            f"GSTIN: {gstin}",
            f"Business State: {supplier_state}",
            f"Place of Supply: {place_state}"
        ])

    if person_display:
        lines.append(f"Customer: {person_display}")

    lines.append("------------------------")
    lines.append("*ITEM DETAILS*")

    if items:

        for index, item in enumerate(items, 1):

            result = item["result"]

            lines.append(
                f"\n{index}. {item['name']}"
            )

            lines.append(
                f"Qty: {item['qty']} × {rupees(item['price'])}"
            )

            if gst_enabled:

                lines.append(
                    f"GST Rate: {item['rate']}%"
                )

                lines.append(
                    f"Taxable Amount: {rupees(result['base'])}"
                )

                add_tax_breakup(
                    lines,
                    result,
                    item["rate"],
                    same_state
                )

                lines.append(
                    f"Item GST: {rupees(result['tax'])}"
                )

            lines.append(
                f"Item Total: {rupees(result['total'])}"
            )

    else:

        lines.append("(Add items above)")

    lines.append("------------------------")

    lines.append(
        f"Taxable Subtotal: {rupees(subtotal)}"
    )

    if gst_enabled:

        lines.append(
            f"Total GST: {rupees(total_gst)}"
        )

        if same_state:

            lines.append(
                f"Total CGST: {rupees(total_cgst)}"
            )

            lines.append(
                f"Total SGST: {rupees(total_sgst)}"
            )

        else:

            lines.append(
                f"Total IGST: {rupees(total_gst)}"
            )

    lines.append(
        f"*GRAND TOTAL: {rupees(grand_total)}*"
    )


# =====================================================
# COACHING / TUITION FEE
# =====================================================

else:

    st.subheader("Institute Details")

    col1, col2 = st.columns(2)

    with col1:

        institute = st.text_input(
            "Coaching / Tutor Name",
            placeholder="e.g. Apex Physics Classes"
        )

        student_name = st.text_input(
            "Student Name",
            placeholder="e.g. Aman Verma"
        )

        batch_name = st.text_input(
            "Class / Batch",
            placeholder="e.g. Class 12 Morning Batch"
        )

    with col2:

        upi = st.text_input(
            "Your UPI ID (Optional)",
            placeholder="e.g. 9876543210@upi"
        )

        cust_phone = st.text_input(
            "Student / Parent WhatsApp (10 digits)",
            placeholder="e.g. 9876543210"
        )

        fee_month = st.text_input(
            "Fee Month / Term",
            value=datetime.now().strftime("%B %Y")
        )

    business_display = institute.strip() or "Coaching Institute"
    person_display = student_name.strip()

    batch_period_display = (
        f"{batch_name.strip()} | {fee_month.strip()}"
    ).strip(" |")

    # -------------------------------------------------
    # COACHING GST SETTINGS
    # -------------------------------------------------

    st.divider()
    st.subheader("GST Settings — Coaching")

    gst_enabled = st.checkbox(
        "Enable GST for Coaching Fee Receipts",
        key="coaching_gst_enabled"
    )

    if gst_enabled:

        c1, c2 = st.columns(2)

        with c1:

            gstin = st.text_input(
                "Institute GSTIN",
                placeholder="15-character GSTIN",
                key="coaching_gstin"
            ).strip().upper()

            supplier_state = st.selectbox(
                "Institute State",
                list(STATES.keys()),
                key="coaching_supplier_state"
            )

        with c2:

            place_state = st.selectbox(
                "Place of Supply State",
                list(STATES.keys()),
                key="coaching_place_state"
            )

            gst_rate = st.selectbox(
                "Applicable GST Rate",
                GST_RATES,
                index=3,
                format_func=lambda x: f"{x}%",
                key="coaching_gst_rate"
            )

        price_type = st.radio(
            "Fee Amount Type",
            [
                "GST Exclusive",
                "GST Inclusive"
            ],
            key="coaching_price_type"
        )

        gst_inclusive = price_type == "GST Inclusive"

        same_state = supplier_state == place_state

        gst_valid, gst_error = validate_gstin(
            gstin,
            STATES[supplier_state]
        )

        if not gst_valid:
            st.error(gst_error)

        st.warning(
            "Coaching and educational services can have different "
            "GST exemptions and tax treatments. Confirm the applicable "
            "classification, rate and place of supply before charging GST."
        )

    # -------------------------------------------------
    # FEE INPUTS
    # -------------------------------------------------

    st.divider()
    st.subheader("Fee Details")

    c1, c2 = st.columns(2)

    with c1:

        paid_amt = st.number_input(
            "Amount Paid Now (₹)",
            min_value=0.0,
            value=0.0,
            step=100.0
        )

    with c2:

        due_amt = st.number_input(
            "Pending Fee Amount (₹)",
            min_value=0.0,
            value=0.0,
            step=100.0
        )

    # -------------------------------------------------
    # COACHING CALCULATIONS
    # -------------------------------------------------

    if gst_enabled:

        paid_result = calculate_gst(
            paid_amt,
            gst_rate,
            gst_inclusive
        )

        due_result = calculate_gst(
            due_amt,
            gst_rate,
            gst_inclusive
        )

    else:

        paid_result = calculate_gst(
            paid_amt,
            0,
            False
        )

        due_result = calculate_gst(
            due_amt,
            0,
            False
        )

    paid_final = paid_result["total"]
    due_final = due_result["total"]

    total_fee = paid_final + due_final

    total_taxable = (
        paid_result["base"] + due_result["base"]
    )

    total_gst = (
        paid_result["tax"] + due_result["tax"]
    )

    total_cgst = (
        paid_result["cgst"] + due_result["cgst"]
    )

    total_sgst = (
        paid_result["sgst"] + due_result["sgst"]
    )

    # -------------------------------------------------
    # COACHING SUMMARY
    # -------------------------------------------------

    st.subheader("Fee Summary")

    st.metric(
        "Total Fee Including GST",
        rupees(total_fee)
    )

    st.metric(
        "Amount Paid Including GST",
        rupees(paid_final)
    )

    st.metric(
        "Pending Balance Including GST",
        rupees(due_final)
    )

    if gst_enabled:

        st.divider()

        st.subheader("GST Calculation")

        st.metric(
            "Taxable Fee",
            rupees(total_taxable)
        )

        st.metric(
            "Total GST",
            rupees(total_gst)
        )

        if same_state:

            c1, c2 = st.columns(2)

            c1.metric("CGST", rupees(total_cgst))
            c2.metric("SGST", rupees(total_sgst))

        else:

            st.metric(
                "IGST",
                rupees(total_gst)
            )

    pay_amount = due_final
    paid_record = paid_final
    due_record = due_final

    # -------------------------------------------------
    # COACHING RECEIPT TEXT
    # -------------------------------------------------

    lines = [
        f"*{business_display.upper()} — FEE RECEIPT*",
        f"Receipt No: {receipt_id}",
        f"Date: {today}"
    ]

    if gst_enabled:

        lines.extend([
            f"GSTIN: {gstin}",
            f"Institute State: {supplier_state}",
            f"Place of Supply: {place_state}"
        ])

    if person_display:
        lines.append(f"Student: {person_display}")

    if batch_name.strip():
        lines.append(f"Batch: {batch_name.strip()}")

    if fee_month.strip():
        lines.append(f"Period: {fee_month.strip()}")

    lines.append("------------------------")

    if gst_enabled:

        add_gst_section(
            lines,
            "PAID FEE TAX BREAKUP",
            paid_result,
            gst_rate,
            same_state
        )

        lines.append(
            f"*Paid Including GST: {rupees(paid_final)}*"
        )

        add_gst_section(
            lines,
            "PENDING FEE TAX BREAKUP",
            due_result,
            gst_rate,
            same_state
        )

        lines.append(
            f"*Pending Including GST: {rupees(due_final)}*"
        )

        lines.append(
            f"Total GST: {rupees(total_gst)}"
        )

    else:

        lines.append(
            f"Paid: {rupees(paid_final)}"
        )

        lines.append(
            f"Pending Due: {rupees(due_final)}"
        )

    lines.append("------------------------")

    lines.append(
        f"*TOTAL FEE: {rupees(total_fee)}*"
    )

    if due_final == 0 and total_fee > 0:
        lines.append("Status: *PAID IN FULL*")

    elif due_final > 0:
        lines.append("Status: *PARTIALLY PAID*")

    else:
        lines.append("Status: *NO PAYMENT RECORDED*")


# =====================================================
# UPI PAYMENT LINK
# =====================================================

if upi.strip() and pay_amount > 0:

    upi_link = (
        "upi://pay?"
        f"pa={urllib.parse.quote(upi.strip(), safe='@')}"
        f"&pn={urllib.parse.quote(business_display)}"
        f"&am={pay_amount:.2f}"
        "&cu=INR"
    )

    label = (
        "Pay Pending Fee via UPI"
        if not is_shop
        else "Pay via UPI"
    )

    lines.append(
        f"\n💳 {label}:\n{upi_link}"
    )


lines.append("\nMade with ParchiPay by DigiNebula")

bill_text = "\n".join(lines)


# =====================================================
# RECEIPT VALIDATION
# =====================================================

receipt_amount_valid = (
    paid_record + due_record > 0
)

receipt_valid = (
    receipt_amount_valid
    and (not gst_enabled or gst_valid)
)

if not receipt_amount_valid:
    st.info("Add an item or enter a fee amount to create a receipt.")


# =====================================================
# RECEIPT PREVIEW
# =====================================================

st.divider()

st.subheader("Receipt Preview")

st.code(
    bill_text,
    language=None
)


# =====================================================
# WHATSAPP
# =====================================================

digits = get_phone(cust_phone)

encoded_bill = urllib.parse.quote(bill_text)

base = "https://api.whatsapp.com/send"

wa_url = (
    f"{base}?phone={digits}&text={encoded_bill}"
    if digits
    else f"{base}?text={encoded_bill}"
)

st.divider()

b1, b2 = st.columns(2)

with b1:

    st.link_button(
        "📲 Send Receipt on WhatsApp",
        wa_url,
        use_container_width=True,
        type="primary",
        disabled=not receipt_valid
    )

with b2:

    save_clicked = st.button(
        "💾 Save to Cloud History",
        use_container_width=True,
        disabled=not receipt_valid
    )


# =====================================================
# SAVE TO SUPABASE
# =====================================================

if save_clicked:

    if supabase is None:

        st.error(
            "Add SUPABASE_URL and SUPABASE_KEY "
            "in Streamlit App Settings → Secrets."
        )

    else:

        try:

            supabase.table("parchipay_records").insert({

                "receipt_type": (
                    "shop" if is_shop else "coaching"
                ),

                "business_name": business_display,

                "upi_id": upi.strip() or None,

                "person_name": person_display or None,

                "person_phone": digits or None,

                "batch_or_period": batch_period_display or None,

                "amount_paid": float(paid_record),

                "amount_due": float(due_record),

                "receipt_text": bill_text

            }).execute()

            st.success(
                f"Receipt {receipt_id} saved successfully!"
            )

            # Create a new receipt number for the next receipt.
            st.session_state[f"receipt_id_{mode_key}"] = (
                str(uuid.uuid4()).upper()
            )

        except Exception as e:

            st.error(
                f"Could not save receipt: {e}"
            )


# =====================================================
# SAVED HISTORY
# =====================================================

if supabase is not None:

    with st.expander(
        "📜 View Saved History & Pending Dues"
    ):

        default_search = (
            business_display
            if business_display not in [
                "My Store",
                "Coaching Institute"
            ]
            else ""
        )

        search_biz = st.text_input(
            "Enter your exact Shop or Coaching Name",
            value=default_search
        )

        if search_biz.strip():

            try:

                res = (
                    supabase.table("parchipay_records")
                    .select(
                        "created_at, receipt_type, person_name, "
                        "batch_or_period, amount_paid, amount_due"
                    )
                    .eq(
                        "business_name",
                        search_biz.strip()
                    )
                    .order(
                        "created_at",
                        desc=True
                    )
                    .limit(20)
                    .execute()
                )

                if res.data:

                    st.dataframe(
                        res.data,
                        use_container_width=True
                    )

                else:

                    st.caption(
                        "No records found for this business name."
                    )

            except Exception as e:

                st.error(
                    f"Could not load history: {e}"
                )
