
import urllib.parse
from datetime import datetime
import streamlit as st
from supabase import create_client

st.set_page_config(
    page_title="ParchiPay by DigiNebula — WhatsApp Bill & Fee Receipt Maker",
    page_icon="ParchiPay WhatsApp Receipt Logo.png",
    layout="centered"
)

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

st.image("ParchiPay WhatsApp Receipt Logo.png", width=90)
st.title("ParchiPay")
st.caption("Instant WhatsApp bills & coaching fee receipts with UPI pay links — by DigiNebula.")

mode = st.radio(
    "Select Receipt Type",
    ["🛒 Shop / Order Bill", "🎓 Coaching / Tuition Fee"],
    horizontal=True
)

today = datetime.now().strftime("%d %b %Y")
lines = []
pay_amount = 0.0
paid_record = 0.0
due_record = 0.0
person_display = ""
batch_period_display = ""

if mode == "🛒 Shop / Order Bill":

    col1, col2 = st.columns(2)

    with col1:
        shop = st.text_input(
            "Shop / Business Name",
            placeholder="e.g., Sharma Kirana Store"
        )
        cust_name = st.text_input(
            "Customer Name (Optional)",
            placeholder="e.g., Rahul"
        )

    with col2:
        upi = st.text_input(
            "Your UPI ID (Optional)",
            placeholder="e.g., 9876543210@upi"
        )
        cust_phone = st.text_input(
            "Customer WhatsApp (10 digits)",
            placeholder="e.g., 9876543210"
        )

    st.subheader("Items")

    if "rows" not in st.session_state:
        st.session_state.rows = 1

    items = []
    total = 0.0

    for i in range(st.session_state.rows):

        c1, c2, c3 = st.columns([3, 1, 2])

        name = c1.text_input(
            "Item",
            key=f"n_{i}",
            label_visibility="collapsed",
            placeholder="Item name"
        )

        qty = c2.number_input(
            "Qty",
            min_value=1,
            value=1,
            key=f"q_{i}",
            label_visibility="collapsed"
        )

        price = c3.number_input(
            "Price",
            min_value=0.0,
            step=1.0,
            key=f"p_{i}",
            label_visibility="collapsed"
        )

        if name.strip() and price > 0:
            sub = qty * price
            total += sub

            items.append(
                f"{len(items) + 1}. {name.strip()} "
                f"({qty} × ₹{price:.2f}) = ₹{sub:.2f}"
            )

    if st.button("+ Add Another Item"):
        st.session_state.rows += 1
        st.rerun()

    st.metric("Grand Total", f"₹{total:,.2f}")

    business_display = shop.strip() or "My Store"
    person_display = cust_name.strip()

    pay_amount = total
    paid_record = total
    due_record = 0.0

    lines = [
        f"*{business_display.upper()}*",
        f"Date: {today}"
    ]

    if person_display:
        lines.append(f"Customer: {person_display}")

    lines.append("------------------------")
    lines.append("\n".join(items) if items else "(Add items above)")
    lines.append("------------------------")
    lines.append(f"*TOTAL: ₹{total:.2f}*")


else:

    col1, col2 = st.columns(2)

    with col1:
        institute = st.text_input(
            "Coaching / Tutor Name",
            placeholder="e.g., Apex Physics Classes"
        )

        student_name = st.text_input(
            "Student Name",
            placeholder="e.g., Aman Verma"
        )

        batch_name = st.text_input(
            "Class / Batch",
            placeholder="e.g., Class 12 — Morning Batch"
        )

    with col2:
        upi = st.text_input(
            "Your UPI ID (Optional)",
            placeholder="e.g., 9876543210@upi"
        )

        cust_phone = st.text_input(
            "Student / Parent WhatsApp (10 digits)",
            placeholder="e.g., 9876543210"
        )

        fee_month = st.text_input(
            "Fee Month / Term",
            value=datetime.now().strftime("%B %Y")
        )

    f1, f2 = st.columns(2)

    with f1:
        paid_amt = st.number_input(
            "Amount Paid Now (₹)",
            min_value=0.0,
            step=100.0
        )

    with f2:
        due_amt = st.number_input(
            "Pending Balance / Due (₹)",
            min_value=0.0,
            step=100.0
        )

    business_display = institute.strip() or "Coaching Institute"
    person_display = student_name.strip()

    batch_period_display = (
        f"{batch_name.strip()} | {fee_month.strip()}"
    ).strip(" |")

    pay_amount = due_amt if due_amt > 0 else 0.0
    paid_record = paid_amt
    due_record = due_amt

    lines = [
        f"*{business_display.upper()} — FEE RECEIPT*",
        f"Date: {today}"
    ]

    if person_display:
        lines.append(f"Student: {person_display}")

    if batch_name.strip():
        lines.append(f"Batch: {batch_name.strip()}")

    if fee_month.strip():
        lines.append(f"Period: {fee_month.strip()}")

    lines.append("------------------------")
    lines.append(f"✅ *Paid: ₹{paid_amt:.2f}*")

    if due_amt > 0:
        lines.append(f"⏳ *Pending Due: ₹{due_amt:.2f}*")
    else:
        lines.append("Status: *PAID IN FULL*")

    lines.append("------------------------")


# UPI PAYMENT LINK
if upi.strip() and pay_amount > 0:

    upi_link = (
        f"upi://pay?pa={urllib.parse.quote(upi.strip(), safe='@')}"
        f"&pn={urllib.parse.quote(business_display)}"
        f"&am={pay_amount:.2f}&cu=INR"
    )

    label = (
        "Pay Pending Fee via UPI"
        if mode == "🎓 Coaching / Tuition Fee"
        else "Pay via UPI"
    )

    lines.append(f"\n💳 {label}:\n{upi_link}")


lines.append("\nMade with ParchiPay by DigiNebula")

bill_text = "\n".join(lines)


# RECEIPT PREVIEW
st.subheader("Receipt Preview")
st.code(bill_text, language=None)


# WHATSAPP LINK
digits = "".join(ch for ch in cust_phone if ch.isdigit())

wa_phone = (
    f"91{digits}" if len(digits) == 10 else digits
)

encoded_bill = urllib.parse.quote(bill_text)

base = "https://api." + "whatsapp.com" + "/send"

wa_url = (
    f"{base}?phone={wa_phone}&text={encoded_bill}"
    if wa_phone
    else f"{base}?text={encoded_bill}"
)


# ACTION BUTTONS
b1, b2 = st.columns(2)

with b1:
    st.link_button(
        "📲 Send Receipt on WhatsApp",
        wa_url,
        use_container_width=True,
        type="primary"
    )

with b2:

    if st.button(
        "💾 Save to Cloud History",
        use_container_width=True
    ):

        if supabase is None:

            st.error(
                "Add SUPABASE_URL and SUPABASE_KEY "
                "in Streamlit App Settings → Secrets."
            )

        elif (paid_record + due_record) <= 0:

            st.warning(
                "Enter an item or fee amount before saving."
            )

        else:

            try:
                supabase.table("parchipay_records").insert({

                    "receipt_type": (
                        "coaching"
                        if mode == "🎓 Coaching / Tuition Fee"
                        else "shop"
                    ),

                    "business_name": business_display,
                    "upi_id": upi.strip() or None,
                    "person_name": person_display or None,
                    "person_phone": wa_phone or None,
                    "batch_or_period": batch_period_display or None,
                    "amount_paid": paid_record,
                    "amount_due": due_record,
                    "receipt_text": bill_text,

                }).execute()

                st.success("Saved to Supabase!")

            except Exception as e:
                st.error(f"Could not save receipt: {e}")


# SAVED HISTORY
if supabase is not None:

    with st.expander("📜 View Saved History & Pending Dues"):

        default_search = (
            business_display
            if business_display not in ["My Store", "Coaching Institute"]
            else ""
        )

        search_biz = st.text_input(
            "Enter your exact Shop or Coaching Name to load records",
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
                    .eq("business_name", search_biz.strip())
                    .order("created_at", desc=True)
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
                        "No records found yet for this business name."
                    )

            except Exception as e:
                st.error(f"Could not load history: {e}")
