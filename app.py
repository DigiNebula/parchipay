import urllib.parse
from datetime import datetime
import streamlit as st

st.set_page_config(page_title="ParchiPay by DigiNebula — WhatsApp Bill & UPI Maker", page_icon="logo.png", layout="centered")

st.image("logo.png", width=90)
st.title("ParchiPay")
st.caption("Instant WhatsApp bills with a direct UPI pay link — by DigiNebula.")

col1, col2 = st.columns(2)
with col1:
    shop = st.text_input("Shop / Business Name", placeholder="e.g., Sharma Kirana Store")
    cust_name = st.text_input("Customer Name (Optional)", placeholder="e.g., Rahul")
with col2:
    upi = st.text_input("Your UPI ID (Optional)", placeholder="e.g., 9876543210@upi")
    cust_phone = st.text_input("Customer WhatsApp (10 digits)", placeholder="e.g., 9876543210")

st.subheader("Items")
if "rows" not in st.session_state:
    st.session_state.rows = 1

items = []
total = 0.0

for i in range(st.session_state.rows):
    c1, c2, c3 = st.columns([3, 1, 2])
    name = c1.text_input("Item", key=f"n_{i}", label_visibility="collapsed", placeholder="Item name")
    qty = c2.number_input("Qty", min_value=1, value=1, key=f"q_{i}", label_visibility="collapsed")
    price = c3.number_input("Price", min_value=0.0, step=1.0, key=f"p_{i}", label_visibility="collapsed")
    if name.strip() and price > 0:
        sub = qty * price
        total += sub
        items.append(f"{len(items) + 1}. {name.strip()} ({qty} × ₹{price:.2f}) = ₹{sub:.2f}")

if st.button("+ Add Another Item"):
    st.session_state.rows += 1
    st.rerun()

st.metric("Grand Total", f"₹{total:,.2f}")

shop_display = shop.strip() or "My Store"
today = datetime.now().strftime("%d %b %Y")

lines = [f"*{shop_display.upper()}*", f"Date: {today}"]
if cust_name.strip():
    lines.append(f"Customer: {cust_name.strip()}")
lines.append("------------------------")
lines.append("\n".join(items) if items else "(Add items above)")
lines.append("------------------------")
lines.append(f"*TOTAL: ₹{total:.2f}*")

if upi.strip() and total > 0:
    upi_link = (
        f"upi://pay?pa={urllib.parse.quote(upi.strip())}"
        f"&pn={urllib.parse.quote(shop_display)}"
        f"&am={total:.2f}&cu=INR"
    )
    lines.append(f"\n💳 Pay via UPI:\n{upi_link}")

lines.append("\nMade with ParchiPay by DigiNebula")
bill_text = "\n".join(lines)

st.subheader("Receipt Preview")
st.code(bill_text, language=None)

digits = "".join(ch for ch in cust_phone if ch.isdigit())
wa_phone = f"91{digits}" if len(digits) == 10 else digits
encoded_bill = urllib.parse.quote(bill_text)
wa_url = f"https://wa.me{wa_phone}?text={encoded_bill}" if wa_phone else f"https://wa.me{encoded_bill}"

st.link_button("📲 Send Bill on WhatsApp", wa_url, use_container_width=True, type="primary")
