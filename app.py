import json
import requests
import re
import html as html_lib
import base64
import uuid
import urllib.parse
from io import BytesIO
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
)

import streamlit as st
import streamlit.components.v1 as components
from supabase import create_client


# =========================================================
# PAGE CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="ParchiPay by DigiNebula — WhatsApp Bill & Fee Receipt Maker",
    page_icon="ParchiPay Web Icon.png",
    layout="centered",
)

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
# Quick-pick shortcuts only; they are not a complete GST rate catalogue.
# The correct rate must be checked against the current HSN/SAC notification.
STANDARD_GST_RATES = [5, 18, 40]

STATES = {
    "Andhra Pradesh": "37", "Arunachal Pradesh": "12", "Assam": "18",
    "Bihar": "10", "Chhattisgarh": "22", "Goa": "30", "Gujarat": "24",
    "Haryana": "06", "Himachal Pradesh": "02", "Jharkhand": "20",
    "Karnataka": "29", "Kerala": "32", "Madhya Pradesh": "23",
    "Maharashtra": "27", "Manipur": "14", "Meghalaya": "17",
    "Mizoram": "15", "Nagaland": "13", "Odisha": "21", "Punjab": "03",
    "Rajasthan": "08", "Sikkim": "11", "Tamil Nadu": "33",
    "Telangana": "36", "Tripura": "16", "Uttar Pradesh": "09",
    "Uttarakhand": "05", "West Bengal": "19",
    "Andaman and Nicobar Islands": "35", "Chandigarh": "04",
    "Dadra and Nagar Haveli and Daman and Diu": "26", "Delhi": "07",
    "Jammu and Kashmir": "01", "Ladakh": "38", "Lakshadweep": "31",
    "Puducherry": "34",
}


# =========================================================
# SUPABASE — SESSION-SCOPED CLIENT
# =========================================================

def init_supabase():
    if "parchipay_supabase" not in st.session_state:
        try:
            st.session_state.parchipay_supabase = create_client(
                st.secrets["SUPABASE_URL"],
                st.secrets["SUPABASE_KEY"],
            )
        except Exception:
            st.error(
                "Unable to connect to ParchiPay services. "
                "Please try again later."
            )
            return None

    return st.session_state.parchipay_supabase


supabase = init_supabase()


# =========================================================
# HELPERS
# =========================================================

def money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def rupees(value):
    return f"₹{money(value):,.2f}"


def make_invoice_pdf(data):
    """Build a real A4 PDF invoice/receipt from the current bill data."""
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=16 * mm,
        leftMargin=16 * mm,
        topMargin=15 * mm,
        bottomMargin=16 * mm,
        title=f"{data['document_title']} - {data['reference']}",
        author="ParchiPay by DigiNebula",
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="PPBrand", parent=styles["Title"], fontName="Helvetica-Bold",
        fontSize=19, leading=23, alignment=0, textColor=colors.HexColor("#14213d"),
        spaceAfter=3,
    ))
    styles.add(ParagraphStyle(
        name="PPSub", parent=styles["Normal"], fontSize=8, leading=11,
        textColor=colors.HexColor("#64748b"),
    ))
    styles.add(ParagraphStyle(
        name="PPSection", parent=styles["Heading3"], fontSize=9, leading=12,
        textColor=colors.HexColor("#334155"), spaceBefore=9, spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="PPCell", parent=styles["Normal"], fontSize=7.5, leading=10,
        wordWrap="CJK",
    ))
    styles.add(ParagraphStyle(
        name="PPCellRight", parent=styles["PPCell"], alignment=TA_RIGHT,
    ))
    styles.add(ParagraphStyle(
        name="PPStatus", parent=styles["Normal"], fontSize=9, leading=12,
        textColor=colors.HexColor("#0f766e"), alignment=TA_CENTER,
    ))

    def safe(value):
        # ReportLab's built-in Helvetica fonts are not full Unicode fonts.
        # Keep the PDF generation reliable for names entered in common scripts.
        text = str(value if value is not None else "")
        text = text.replace("₹", "INR ").replace("—", "-").replace("–", "-")
        text = text.replace("’", "'").replace("“", '"').replace("”", '"')
        # The built-in PDF fonts are not full Unicode fonts; replace any
        # remaining unsupported glyphs instead of failing PDF creation.
        text = text.encode("latin-1", "replace").decode("latin-1")
        return html_lib.escape(text)

    def cell(value, right=False):
        return Paragraph(safe(value), styles["PPCellRight"] if right else styles["PPCell"])

    story = []
    heading = Table([
        [
            [Paragraph(safe(data["business_display"] or "Business"), styles["PPBrand"]),
             Paragraph("Prepared with ParchiPay by DigiNebula", styles["PPSub"])],
            [Paragraph(safe(data["document_title"]), styles["Heading2"]),
             Paragraph(safe(data["status_text"]), styles["PPSub"])],
        ]
    ], colWidths=[105 * mm, 74 * mm])
    heading.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, -1), 1.2, colors.HexColor("#1e293b")),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.extend([heading, Spacer(1, 7)])

    detail_pairs = [
        ("Document No.", data.get("invoice_number_display")),
        ("Receipt Reference", data.get("reference")),
        ("Date", data.get("today")),
        ("Customer / Student", data.get("person_display")),
        ("Class / Batch", data.get("batch_name") if not data["is_shop"] else ""),
        ("Fee Period", data.get("fee_month") if not data["is_shop"] else ""),
        ("Owner / Tutor", data.get("owner_name")),
        ("Business Phone", data.get("business_phone")),
        ("UPI ID", data.get("upi")),
        ("GSTIN", data.get("gstin")),
        ("Business Address", data.get("business_address")),
        ("Supplier State", data.get("supplier_state")),
        ("Place of Supply", data.get("place_state")),
        ("Customer Address", data.get("customer_address")),
        ("Customer GSTIN", data.get("customer_gstin")),
    ]
    detail_pairs = [(label, value) for label, value in detail_pairs if value not in (None, "")]
    if detail_pairs:
        story.append(Paragraph("DOCUMENT & PARTY DETAILS", styles["PPSection"]))
        detail_rows = [[cell(label), cell(value)] for label, value in detail_pairs]
        detail_table = Table(detail_rows, colWidths=[43 * mm, 136 * mm], hAlign="LEFT")
        detail_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#64748b")),
            ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#e2e8f0")),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(detail_table)

    story.append(Paragraph("ITEM / FEE DETAILS", styles["PPSection"]))
    headers = ["#", "Description", "Qty", "Unit Price", "Taxable", "GST", "Amount"]
    item_rows = [[cell(h) for h in headers]]
    if data["is_shop"]:
        for index, item in enumerate(data.get("items", []), 1):
            result = item.get("result", {})
            description = item.get("name", "")
            if item.get("hsn_sac"):
                description += f" (HSN/SAC: {item['hsn_sac']})"
            item_rows.append([
                cell(index), cell(description), cell(item.get("qty", ""), True),
                cell(f"INR {money(item.get('price', 0)):,.2f}", True),
                cell(f"INR {money(result.get('base', 0)):,.2f}", True),
                cell(f"INR {money(result.get('tax', 0)):,.2f}", True),
                cell(f"INR {money(result.get('total', 0)):,.2f}", True),
            ])
    else:
        item_rows.append([
            cell(1), cell("Fee payment" + (f" — {data.get('batch_name')}" if data.get("batch_name") else "")),
            cell("—"), cell("—"),
            cell(f"INR {money(data.get('paid_base', 0)):,.2f}", True),
            cell(f"INR {money(data.get('paid_tax', 0)):,.2f}", True),
            cell(f"INR {money(data.get('paid_final', 0)):,.2f}", True),
        ])
        if money(data.get("due_final", 0)) > ZERO:
            item_rows.append([
                cell(2), cell("Pending fee balance"), cell("—"), cell("—"),
                cell(f"INR {money(data.get('due_base', 0)):,.2f}", True),
                cell(f"INR {money(data.get('due_tax', 0)):,.2f}", True),
                cell(f"INR {money(data.get('due_final', 0)):,.2f}", True),
            ])
    if len(item_rows) == 1:
        item_rows.append([cell("—"), cell("No line items"), cell("—"), cell("—"), cell("—"), cell("—"), cell("—")])

    item_table = Table(
        item_rows,
        colWidths=[8 * mm, 57 * mm, 13 * mm, 27 * mm, 27 * mm, 22 * mm, 25 * mm],
        repeatRows=1,
        hAlign="LEFT",
    )
    item_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#334155")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#dbe2ea")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(item_table)

    story.append(Paragraph("PAYMENT SUMMARY", styles["PPSection"]))
    total_rows = [
        [cell("Subtotal / Taxable Value"), cell(f"INR {money(data.get('subtotal_value', 0)):,.2f}", True)],
    ]
    if data.get("gst_enabled"):
        if data.get("same_state"):
            total_rows.extend([
                [cell("CGST"), cell(f"INR {money(data.get('total_cgst', 0)):,.2f}", True)],
                [cell("SGST"), cell(f"INR {money(data.get('total_sgst', 0)):,.2f}", True)],
            ])
        else:
            total_rows.append([cell("IGST"), cell(f"INR {money(data.get('total_gst', 0)):,.2f}", True)])
        total_rows.append([cell("Total GST"), cell(f"INR {money(data.get('total_gst', 0)):,.2f}", True)])
    total_rows.extend([
        [cell("Amount Paid"), cell(f"INR {money(data.get('paid_value', 0)):,.2f}", True)],
        [cell("Balance Due"), cell(f"INR {money(data.get('due_value', 0)):,.2f}", True)],
        [cell("Grand Total" if data["is_shop"] else "Total Fee"), cell(f"INR {money(data.get('grand_value', 0)):,.2f}", True)],
    ])
    totals_table = Table(total_rows, colWidths=[125 * mm, 54 * mm], hAlign="RIGHT")
    totals_table.setStyle(TableStyle([
        ("LINEABOVE", (0, -1), (-1, -1), 1.2, colors.HexColor("#1e293b")),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#f1f5f9")),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([Spacer(1, 5), totals_table, Spacer(1, 12)])
    status_box = Table([[Paragraph(
        f"<b>{safe(data['status_text'])}</b><br/>{safe(data['document_status'])}: {safe(data['status_reason'])}",
        styles["PPStatus"]
    )]], colWidths=[179 * mm])
    status_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eff6ff")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#bfdbfe")),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.extend([
        status_box,
        Spacer(1, 12),
        Paragraph("Thank you. This document was created using ParchiPay by DigiNebula.", styles["PPSub"]),
    ])

    document.build(story)
    return buffer.getvalue()


def display_rate(rate):
    value = Decimal(str(rate)).normalize()
    return f"{format(value, 'f')}%"


def calculate_gst(amount, rate, inclusive):
    """Calculate one line's GST. The caller must supply a legally verified rate."""
    amount = money(amount)
    rate = Decimal(str(rate))

    if inclusive:
        base = money(amount / (Decimal("1") + rate / Decimal("100")))
        tax = amount - base
        total = amount
    else:
        base = amount
        tax = money(base * rate / Decimal("100"))
        total = base + tax

    return {
        "base": base,
        "tax": tax,
        "total": total,
        "cgst": money(tax / Decimal("2")),
        "sgst": tax - money(tax / Decimal("2")),
        "igst": tax,
    }


def no_gst_result(amount):
    amount = money(amount)
    return {
        "base": amount, "tax": ZERO, "total": amount,
        "cgst": ZERO, "sgst": ZERO, "igst": ZERO,
    }


def validate_gstin(gstin, state_code):
    gstin = gstin.strip().upper()
    pattern = (
        r"^[0-9]{2}[A-Z]{5}[0-9]{4}"
        r"[A-Z][1-9A-Z]Z[0-9A-Z]$"
    )
    if not re.fullmatch(pattern, gstin):
        return False, "Enter a GSTIN in the correct 15-character format."
    if gstin[:2] != state_code:
        return False, "GSTIN state code does not match the selected business state."
    return True, ""


def get_phone(number):
    digits = "".join(ch for ch in number if ch.isdigit())
    if len(digits) == 10:
        return "91" + digits
    if len(digits) == 12 and digits.startswith("91"):
        return digits
    return ""


def tax_breakup_lines(result, rate, same_state):
    lines = []
    if same_state:
        half_rate = Decimal(str(rate)) / Decimal("2")
        lines.append(f"CGST ({display_rate(half_rate)}): {rupees(result['cgst'])}")
        lines.append(f"SGST ({display_rate(half_rate)}): {rupees(result['sgst'])}")
    else:
        lines.append(f"IGST ({display_rate(rate)}): {rupees(result['igst'])}")
    return lines


def add_gst_profile(prefix, title):
    """Collect and validate the supplier's GST status and basic place-of-supply details."""
    st.subheader(title)
    status = st.selectbox(
        "GST registration / scheme",
        [
            "Not GST registered",
            "Regular GST registration",
            "Composition scheme",
        ],
        key=f"{prefix}_gst_status",
        help="Choose the actual registration status of this business.",
    )

    profile = {
        "status": status,
        "gstin": "",
        "gstin_valid": False,
        "supplier_state": "",
        "place_state": "",
        "same_state": True,
        "price_inclusive": False,
        "document_type": "Payment Receipt / Non-GST Bill",
        "invoice_number": "",
        "supplier_address": "",
        "customer_address": "",
        "customer_gstin": "",
        "valid": True,
        "errors": [],
    }

    if status == "Not GST registered":
        st.info(
            "ParchiPay will create a normal bill/payment receipt. "
            "GST charging and GST tax-invoice options will remain disabled."
        )
        return profile

    c1, c2 = st.columns(2)
    with c1:
        profile["gstin"] = st.text_input(
            "Business GSTIN",
            key=f"{prefix}_gstin",
            placeholder="15-character GSTIN",
        ).strip().upper()
        profile["supplier_state"] = st.selectbox(
            "Business State",
            list(STATES.keys()),
            key=f"{prefix}_supplier_state",
        )
    with c2:
        profile["place_state"] = st.selectbox(
            "Place of Supply State",
            list(STATES.keys()),
            key=f"{prefix}_place_state",
        )
        profile["invoice_number"] = st.text_input(
            "Document serial number",
            key=f"{prefix}_document_number",
            placeholder="Enter your next serial number",
            help="Enter the business's properly maintained consecutive financial-year serial number. ParchiPay does not generate or verify statutory numbering.",
        ).strip()

    profile["supplier_address"] = st.text_area(
        "Supplier's registered / business address",
        key=f"{prefix}_supplier_address",
        height=70,
    )
    profile["customer_address"] = st.text_input(
        "Customer address (where applicable)",
        key=f"{prefix}_customer_address",
    )
    profile["customer_gstin"] = st.text_input(
        "Customer GSTIN (if registered / applicable)",
        key=f"{prefix}_customer_gstin",
    ).strip().upper()

    profile["same_state"] = (
        profile["supplier_state"] == profile["place_state"]
    )

    valid, error = validate_gstin(
        profile["gstin"], STATES[profile["supplier_state"]]
    )
    profile["gstin_valid"] = valid

    if not valid:
        profile["errors"].append(error)
        st.error(error)

    if not profile["invoice_number"]:
        profile["errors"].append("Enter the document serial number.")
        st.error("A document serial number is required for this registered-business document.")

    if not profile["supplier_address"].strip():
        profile["errors"].append("Enter the supplier address.")
        st.error("Enter the supplier's business address.")

    if profile["customer_gstin"]:
        customer_pattern = (
            r"^[0-9]{2}[A-Z]{5}[0-9]{4}"
            r"[A-Z][1-9A-Z]Z[0-9A-Z]$"
        )
        if not re.fullmatch(customer_pattern, profile["customer_gstin"]):
            profile["errors"].append("Customer GSTIN format is invalid.")
            st.error("Customer GSTIN does not match the expected format.")

    if status == "Composition scheme":
        profile["document_type"] = "Bill of Supply — Composition"
        st.warning(
            "Composition taxpayers generally cannot collect GST separately "
            "or issue a GST tax invoice. This mode calculates no GST."
        )
    else:
        supply_type = st.radio(
            "Supply tax treatment",
            ["Taxable supply", "Exempt / nil-rated / non-taxable supply"],
            key=f"{prefix}_supply_treatment",
            help="Select only after confirming the correct legal treatment for this supply.",
        )
        profile["supply_type"] = supply_type
        if supply_type == "Taxable supply":
            profile["document_type"] = "Tax Invoice"
        else:
            profile["document_type"] = "Bill of Supply"
            st.warning(
                "Use this option only when the supply is legally eligible "
                "for exempt / nil-rated / non-taxable treatment."
            )

    # Review Mode: these are user attestations, not automatic GSTN verification.
    profile["review_checks"] = {}

    profile["review_checks"]["registration"] = st.checkbox(
        "I checked the current GST registration status on the official GST portal.",
        key=f"{prefix}_review_registration",
        help="This checkbox records your confirmation; ParchiPay does not perform live GSTIN verification.",
    )
    profile["review_checks"]["invoice_sequence"] = st.checkbox(
        "I confirmed this document number is unique and follows my financial-year sequence.",
        key=f"{prefix}_review_invoice_sequence",
    )
    profile["review_checks"]["place_of_supply"] = st.checkbox(
        "I checked the place-of-supply treatment for this transaction.",
        key=f"{prefix}_review_place_supply",
    )

    if status == "Regular GST registration":
        if profile.get("supply_type") == "Taxable supply":
            profile["review_checks"]["classification"] = st.checkbox(
                "I verified the HSN/SAC classification for this supply.",
                key=f"{prefix}_review_classification",
            )
            profile["review_checks"]["rate"] = st.checkbox(
                "I verified the GST rate against the applicable official notification for the supply date.",
                key=f"{prefix}_review_rate",
            )
        else:
            profile["review_checks"]["exemption"] = st.checkbox(
                "I verified that this supply legally qualifies for the selected exempt / nil-rated / non-taxable treatment.",
                key=f"{prefix}_review_exemption",
            )
    elif status == "Composition scheme":
        profile["review_checks"]["composition"] = st.checkbox(
            "I confirmed that the business is eligible to use the composition scheme.",
            key=f"{prefix}_review_composition",
        )

    profile["valid"] = len(profile["errors"]) == 0
    profile["review_pending"] = [
        name for name, checked in profile["review_checks"].items() if not checked
    ]
    return profile


def select_item_gst_rate(prefix, index):
    """Rate picker with an auditable manual override; does not certify legality."""
    choice = st.selectbox(
        "GST rate",
        [f"{rate}%" for rate in STANDARD_GST_RATES] + ["Custom — verify legally"],
        index=1,
        key=f"{prefix}_rate_choice_{index}",
    )
    st.caption("Quick picks are shortcuts, not a complete rate list. Confirm the exact rate for the HSN/SAC and supply date.")
    if choice == "Custom — verify legally":
        rate = st.number_input(
            "Custom GST rate (%)",
            min_value=0.0,
            max_value=100.0,
            value=18.0,
            step=0.1,
            key=f"{prefix}_custom_rate_{index}",
        )
        reason = st.text_input(
            "Reason / verification reference for custom rate",
            key=f"{prefix}_custom_reason_{index}",
            placeholder="e.g. applicable notification / CA confirmation",
        ).strip()
        confirmed = st.checkbox(
            "I have independently verified that this rate applies to this item.",
            key=f"{prefix}_custom_confirm_{index}",
        )
        return Decimal(str(rate)), reason, confirmed, True

    return Decimal(choice.replace("%", "")), "", True, False


def new_reference(mode_key):
    key = f"receipt_reference_{mode_key}"
    if key not in st.session_state:
        st.session_state[key] = str(uuid.uuid4()).split("-")[0].upper()
    return st.session_state[key]


def load_business_profile(profile_type):
    """Load only the four business identity fields saved for this account."""
    if not is_authenticated:
        return {}
    try:
        response = (
            supabase.table("parchipay_business_profiles")
            .select("id, updated_at, owner_name, business_name, phone, upi_id")
            .eq("user_id", st.session_state["auth_user_id"])
            .eq("profile_type", profile_type)
            .order("updated_at", desc=True)
            .limit(1)
            .execute()
        )
        return response.data[0] if response.data else {}
    except Exception:
        st.warning("Saved business details could not be loaded. You can still enter them manually.")
        return {}


def apply_business_profile_defaults(prefix, saved_profile):
    """Fill the four business fields before their widgets are rendered."""
    if not is_authenticated:
        return

    user_id = st.session_state.get("auth_user_id", "")
    profile_marker = (
        f"{saved_profile.get('id') or 'no-profile'}:"
        f"{saved_profile.get('updated_at') or ''}"
    )
    loaded_key = f"_business_profile_loaded_{user_id}_{prefix}"

    # Refill when the account/profile changes, but do not overwrite edits on
    # ordinary Streamlit reruns while the user is preparing a bill.
    if st.session_state.get(loaded_key) == profile_marker:
        return

    defaults = {
        f"{prefix}_owner_name": saved_profile.get("owner_name") or "",
        f"{prefix}_business_name": saved_profile.get("business_name") or "",
        f"{prefix}_business_phone": saved_profile.get("phone") or "",
        f"{prefix}_upi_id": saved_profile.get("upi_id") or "",
    }
    for key, value in defaults.items():
        st.session_state[key] = value

    st.session_state[loaded_key] = profile_marker


def save_business_profile(profile_type, owner_name, business_name, phone, upi_id):
    """Save only owner name, business name, business phone and business UPI ID."""
    user_id = st.session_state.get("auth_user_id")
    if not user_id:
        return False, "Please log in to save your business profile."

    clean_business_name = (business_name or "").strip()
    if not clean_business_name:
        return False, "Enter your shop or coaching-centre name before saving."

    profile_data = {
        "user_id": user_id,
        "profile_type": profile_type,
        "owner_name": (owner_name or "").strip() or None,
        "business_name": clean_business_name,
        "phone": (phone or "").strip() or None,
        "upi_id": (upi_id or "").strip() or None,

        # Clear older profile fields: GST/address details are entered for each
        # bill and are not part of the saved business profile.
        "address": None,
        "gst_status": "Not GST registered",
        "gstin": None,
        "supplier_state": None,
        "updated_at": datetime.utcnow().isoformat(),
    }

    try:
        existing = (
            supabase.table("parchipay_business_profiles")
            .select("id")
            .eq("user_id", user_id)
            .eq("profile_type", profile_type)
            .order("updated_at", desc=True)
            .limit(1)
            .execute()
        )
        if existing.data:
            supabase.table("parchipay_business_profiles").update(profile_data).eq(
                "id", existing.data[0]["id"]
            ).eq("user_id", user_id).execute()
        else:
            supabase.table("parchipay_business_profiles").insert(profile_data).execute()
        return True, "Business profile saved. These four business details will fill the bill fields next time."
    except Exception:
        return False, "Could not save the business profile. Check the business-profile table and its owner-only RLS policies."


def render_save_business_profile(profile_type, owner_name, business_name, phone, upi_id):
    """Show the profile-save action for both guest and signed-in modes."""
    if st.button("💾 Save Business Profile", key=f"save_{profile_type}_business_profile", use_container_width=True):
        if not is_authenticated:
            st.session_state["show_authentication_screen"] = True
            st.rerun()
        ok, message = save_business_profile(
            profile_type, owner_name, business_name, phone, upi_id
        )
        if ok:
            st.success(message)
        else:
            st.error(message)


# =========================================================
# ACCOUNT DELETION — EDGE FUNCTION HELPERS
# =========================================================

SUPABASE_URL = st.secrets.get("SUPABASE_URL", "").rstrip("/")

DELETION_OTP_URL = (
    f"{SUPABASE_URL}/functions/v1/parchipay-deletion-otp"
    if SUPABASE_URL
    else ""
)

DELETION_PROCESS_URL = (
    f"{SUPABASE_URL}/functions/v1/delete_parchipay_account"
    if SUPABASE_URL
    else ""
)


def call_deletion_process_diagnostic(test_header):
    """Run a non-destructive, admin-authenticated Edge Function diagnostic."""
    try:
        if not DELETION_PROCESS_URL:
            return False, {
                "error": "Account-deletion processing service is not configured."
            }, None

        session = supabase.auth.get_session()
        if not session or not session.access_token:
            return False, {
                "error": "Your session has expired. Please log in again."
            }, None

        headers = {
            "Authorization": f"Bearer {session.access_token}",
            "apikey": st.secrets["SUPABASE_KEY"],
            "Content-Type": "application/json",
            test_header: "true",
        }

        response = requests.post(
            DELETION_PROCESS_URL,
            headers=headers,
            json={},
            timeout=25,
        )

        try:
            result = response.json()
        except ValueError:
            result = {"message": "The function returned a non-JSON response."}

        if not isinstance(result, (dict, list, str, int, float, bool)):
            result = {"message": "The function returned an unsupported response."}

        return response.ok, result, response.status_code

    except requests.Timeout:
        return False, {"error": "Diagnostic request timed out."}, None
    except requests.RequestException:
        return False, {"error": "Could not contact the deletion-processing service."}, None
    except Exception:
        return False, {"error": "The diagnostic could not be completed."}, None


def call_deletion_otp(action, payload):
    """Call the authenticated account-deletion OTP Edge Function."""
    try:
        if not DELETION_OTP_URL:
            return False, {"error": "Account-deletion service is not configured."}

        session = supabase.auth.get_session()
        if not session or not session.access_token:
            return False, {"error": "Your session has expired. Please log in again."}

        headers = {
            "Authorization": f"Bearer {session.access_token}",
            "apikey": st.secrets["SUPABASE_KEY"],
            "Content-Type": "application/json",
        }

        response = requests.post(
            DELETION_OTP_URL,
            headers=headers,
            json={"action": action, **payload},
            timeout=25,
        )

        try:
            result = response.json()
        except ValueError:
            result = {}

        if not isinstance(result, dict):
            result = {}

        if response.ok and result.get("success") is True:
            return True, result

        return False, {
            "error": result.get(
                "message",
                f"Account-deletion service returned HTTP {response.status_code}."
            ),
            "http_status": response.status_code,
        }

    except requests.Timeout:
        return False, {
            "error": "Request timed out. Check your connection before trying again."
        }
    except requests.RequestException:
        return False, {
            "error": "Could not contact the account-deletion service."
        }
    except Exception:
        return False, {
            "error": "An unexpected account-deletion service error occurred."
        }


def call_deletion_process(request_id):
    """
    Process only the freshly verified user's deletion request.
    Auth deletion is performed by the Edge Function after DB cleanup.
    """
    try:
        if not DELETION_PROCESS_URL:
            return False, {
                "error": "Account-deletion processing service is not configured."
            }

        try:
            parsed_request_id = str(uuid.UUID(str(request_id)))
        except (ValueError, TypeError, AttributeError):
            return False, {"error": "The deletion request ID is invalid."}

        session = supabase.auth.get_session()
        if not session or not session.access_token:
            return False, {
                "error": "Your session has expired. Please log in again."
            }

        headers = {
            "Authorization": f"Bearer {session.access_token}",
            "apikey": st.secrets["SUPABASE_KEY"],
            "Content-Type": "application/json",
        }

        response = requests.post(
            DELETION_PROCESS_URL,
            headers=headers,
            json={
                "action": "process",
                "request_id": parsed_request_id,
            },
            timeout=45,
        )

        try:
            result = response.json()
        except ValueError:
            result = {}

        if not isinstance(result, dict):
            result = {}

        completed = (
            response.ok
            and result.get("status") == "completed"
            and result.get("deletion_performed") is True
            and result.get("auth_account_deleted") is True
        )

        if completed:
            return True, result

        return False, {
            "error": result.get(
                "message",
                result.get(
                    "error",
                    f"Deletion was not confirmed. HTTP {response.status_code}."
                )
            ),
            "status": result.get("status", "not_confirmed"),
            "http_status": response.status_code,
        }

    except requests.Timeout:
        return False, {
            "error": (
                "The processing request timed out. Its final outcome is unknown. "
                "Do not submit another processing request; check the deletion audit."
            ),
            "status": "outcome_unknown",
        }
    except requests.RequestException:
        return False, {
            "error": (
                "The processing service could not be reached. "
                "The final outcome is unknown; check the deletion audit before retrying."
            ),
            "status": "outcome_unknown",
        }
    except Exception:
        return False, {
            "error": "An unexpected processing error occurred. Check the deletion audit."
        }


# =========================================================
# AUTHENTICATION — PARCHIPAY V2
# =========================================================


def set_authenticated_user(user):
    if user is None:
        return False

    new_user_id = str(user.id)
    previous_user_id = st.session_state.get("auth_user_id")

    if previous_user_id and previous_user_id != new_user_id:
        st.session_state.pop("deletion_password_verified_user", None)
        st.session_state.pop("deletion_password_verified_expires_at", None)
        st.session_state.pop("deletion_challenge_id", None)
        st.session_state.pop("deletion_challenge_expires_at", None)

    st.session_state["auth_user_id"] = new_user_id
    st.session_state["auth_email"] = user.email or ""
    st.session_state.pop("pending_signup_email", None)
    return True


def authentication_screen():
    # -----------------------------------------------------
    # EMAIL OTP VERIFICATION
    # -----------------------------------------------------

    pending_email = st.session_state.get("pending_signup_email")

    if pending_email:
        st.subheader("Verify your email")

        st.info(f"Enter the six-digit code sent to {pending_email}.")

        with st.form("verify_email_form"):
            otp = st.text_input(
                "Six-digit email OTP",
                max_chars=6,
            ).strip()

            verify_clicked = st.form_submit_button(
                "Verify Email",
                use_container_width=True,
            )

        if verify_clicked:
            if not re.fullmatch(r"[0-9]{6}", otp):
                st.error("Enter a valid six-digit OTP.")
            else:
                try:
                    response = supabase.auth.verify_otp({
                        "email": pending_email,
                        "token": otp,
                        "type": "signup",
                    })

                    if response.user:
                        if set_authenticated_user(response.user):
                            st.success("Email verified successfully.")
                            st.rerun()
                        else:
                            st.error("Could not establish your account session.")
                    else:
                        st.error("Email verification failed. Please try again.")

                except Exception:
                    st.error(
                        "OTP verification failed. Check the code and expiry."
                    )

        if st.button("Resend Verification OTP"):
            try:
                supabase.auth.resend({
                    "type": "signup",
                    "email": pending_email,
                })
                st.success("A new verification code has been requested.")
            except Exception:
                st.error("Could not resend the OTP. Please try again.")

        if st.button("Back to Login"):
            st.session_state.pop("pending_signup_email", None)
            st.rerun()

        return
        

    # -----------------------------------------------------
    # REGISTRATION AND LOGIN
    # -----------------------------------------------------

    register_tab, login_tab = st.tabs([
        "Create Account",
        "Login",
    ])

    with register_tab:
        st.subheader("Create your ParchiPay account")

        with st.form("registration_form"):
            reg_email = st.text_input("Email Address")
            reg_password = st.text_input(
                "Password",
                type="password",
            )
            confirm_password = st.text_input(
                "Confirm Password",
                type="password",
            )

            register_clicked = st.form_submit_button(
                "Create Account",
                use_container_width=True,
            )

        if register_clicked:
            email = reg_email.strip().lower()

            if not email or not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+",
                email,
            ):
                st.error("Enter a valid email address.")

            elif len(reg_password) < 8:
                st.error("Password must contain at least 8 characters.")

            elif reg_password != confirm_password:
                st.error("Passwords do not match.")

            else:
                try:
                    response = supabase.auth.sign_up({
                        "email": email,
                        "password": reg_password,
                    })

                    if response.session and response.user:
                        set_authenticated_user(response.user)
                        st.success("Account created successfully.")
                        st.rerun()

                    elif response.user:
                        st.session_state["pending_signup_email"] = email
                        st.success(
                            "Account created. Verify your email using the OTP."
                        )
                        st.rerun()

                    else:
                        st.error("Account registration could not be completed.")

                except Exception:
                    st.error(
                        "Registration failed. The email may already be registered "
                        "or the password may not meet Supabase requirements."
                    )

    with login_tab:
        st.subheader("Login to ParchiPay")

        with st.form("login_form"):
            login_email = st.text_input("Email Address", key="login_email")
            login_password = st.text_input(
                "Password",
                type="password",
                key="login_password",
            )

            login_clicked = st.form_submit_button(
                "Login",
                use_container_width=True,
            )

        if login_clicked:
            try:
                response = supabase.auth.sign_in_with_password({
                    "email": login_email.strip().lower(),
                    "password": login_password,
                })

                if response.user and set_authenticated_user(response.user):
                    st.success("Login successful.")
                    st.rerun()
                else:
                    st.error("Login could not be completed.")

            except Exception:
                st.error(
                    "Login failed. Check your email and password, "
                    "and verify your email address."
                )


# ---------------------------------------------------------
# AUTHENTICATION GATE — GUEST MODE BY DEFAULT
# ---------------------------------------------------------

if supabase is None:
    st.error("ParchiPay cannot connect to Supabase.")
    st.stop()

# Verify the actual Supabase session on every rerun.
try:
    auth_response = supabase.auth.get_user()
    authenticated_user = auth_response.user
except Exception:
    authenticated_user = None

is_authenticated = authenticated_user is not None

if not is_authenticated:
    st.session_state.pop("auth_user_id", None)
    st.session_state.pop("auth_email", None)
    st.session_state.pop("deletion_password_verified_user", None)
    st.session_state.pop("deletion_password_verified_expires_at", None)
    st.session_state.pop("deletion_challenge_id", None)
    st.session_state.pop("deletion_challenge_expires_at", None)

    st.sidebar.subheader("Guest Mode")
    st.sidebar.caption("You are using ParchiPay without an account.")

    if st.sidebar.button(
        "Login / Create Account",
        use_container_width=True,
        type="primary",
    ):
        st.session_state["show_authentication_screen"] = True
        st.rerun()

    if st.session_state.get("show_authentication_screen", False):
        st.title("ParchiPay Account")
        authentication_screen()

        if st.button("Continue as Guest"):
            st.session_state["show_authentication_screen"] = False
            st.rerun()

        st.stop()

else:
    set_authenticated_user(authenticated_user)
    st.session_state["show_authentication_screen"] = False

    st.sidebar.subheader("My Account")
    st.sidebar.write(st.session_state.get("auth_email", ""))
    st.sidebar.success("Logged-in Mode")

    if st.sidebar.button("Logout", use_container_width=True):
        try:
            supabase.auth.sign_out()
        except Exception:
            pass

        st.session_state.pop("auth_user_id", None)
        st.session_state.pop("auth_email", None)
        st.session_state.pop("pending_signup_email", None)
        st.session_state.pop("deletion_password_verified_user", None)
        st.session_state.pop("deletion_password_verified_expires_at", None)
        st.session_state.pop("deletion_challenge_id", None)
        st.session_state.pop("deletion_challenge_expires_at", None)
        st.session_state.pop("deletion_pending_request_id", None)
        st.session_state.pop("deletion_pending_request_user", None)
        st.session_state.pop("deletion_processing_attempted", None)
        st.session_state.pop("deletion_permanent_confirmation", None)
        st.session_state["show_authentication_screen"] = False

        st.rerun()


# =========================================================
# ADMIN-ONLY — DELETION PROCESSING DIAGNOSTICS
# =========================================================

is_registered_admin = False

if is_authenticated:
    try:
        admin_check = (
            supabase.table("parchipay_admins")
            .select("user_id")
            .eq("user_id", st.session_state["auth_user_id"])
            .limit(1)
            .execute()
        )
        is_registered_admin = bool(admin_check.data)
    except Exception:
        is_registered_admin = False

if is_registered_admin:
    with st.sidebar.expander("Admin Diagnostics"):
        st.caption(
            "These checks only inspect service configuration and connectivity. "
            "They do not approve requests or delete accounts."
        )

        if st.button(
            "Test Function Configuration",
            key="admin_test_deletion_config",
            use_container_width=True,
        ):
            with st.spinner("Checking deletion-function configuration..."):
                ok, diagnostic_result, http_status = (
                    call_deletion_process_diagnostic("x-parchipay-config-test")
                )
            if http_status is not None:
                st.caption(f"HTTP status: {http_status}")
            if ok:
                st.success("Configuration diagnostic request completed.")
            else:
                st.warning("Configuration diagnostic did not complete successfully.")
            st.json(diagnostic_result)

        if st.button(
            "Test Supabase Connectivity",
            key="admin_test_deletion_connectivity",
            use_container_width=True,
        ):
            with st.spinner("Testing deletion-function connectivity..."):
                ok, diagnostic_result, http_status = (
                    call_deletion_process_diagnostic("x-parchipay-connectivity-test")
                )
            if http_status is not None:
                st.caption(f"HTTP status: {http_status}")
            if ok:
                st.success("Connectivity diagnostic request completed.")
            else:
                st.warning("Connectivity diagnostic did not complete successfully.")
            st.json(diagnostic_result)


# =========================================================
# ACCOUNT DELETION — USER-INITIATED, NO ADMIN APPROVAL
# =========================================================

if is_authenticated:
    with st.sidebar.expander("Account Deletion"):

        current_user_id = st.session_state["auth_user_id"]

        st.warning(
            "Deleting your account is permanent. After confirmation, "
            "eligible account data will be deleted and your Supabase Auth "
            "account will be deleted after database cleanup succeeds."
        )

        st.caption(
            "No routine admin approval is required. Records flagged for "
            "possible legal retention cannot be automatically deleted while "
            "the retention policy remains unconfirmed."
        )

        # -----------------------------------------------------
        # STAGE 1 — PASSWORD VERIFICATION
        # -----------------------------------------------------

        st.subheader("Step 1: Verify Password")

        with st.form("deletion_verify_password_form"):
            deletion_password_verify = st.text_input(
                "Current account password",
                type="password",
                key="deletion_password_verify_input",
            )

            verify_password_clicked = st.form_submit_button(
                "Verify Password",
                use_container_width=True,
            )

        if verify_password_clicked:
            if not deletion_password_verify:
                st.error("Enter your current password.")
            else:
                with st.spinner("Verifying account password..."):
                    success, result = call_deletion_otp(
                        "check_password",
                        {"password": deletion_password_verify},
                    )

                if success:
                    st.session_state["deletion_password_verified_user"] = (
                        current_user_id
                    )
                    st.session_state["deletion_password_verified_expires_at"] = (
                        datetime.now().timestamp() + 300
                    )
                    st.success("Password verified successfully.")
                else:
                    st.session_state.pop(
                        "deletion_password_verified_user", None
                    )
                    st.session_state.pop(
                        "deletion_password_verified_expires_at", None
                    )
                    st.error(result.get("error", "Password verification failed."))

        password_verified = (
            st.session_state.get("deletion_password_verified_user")
            == current_user_id
            and datetime.now().timestamp()
            < st.session_state.get(
                "deletion_password_verified_expires_at", 0
            )
        )

        if not password_verified:
            st.session_state.pop("deletion_password_verified_user", None)
            st.session_state.pop(
                "deletion_password_verified_expires_at", None
            )
            st.session_state.pop("deletion_challenge_id", None)
            st.session_state.pop("deletion_challenge_expires_at", None)

        if password_verified:
            st.success("Password verification completed.")

            # -------------------------------------------------
            # STAGE 2 — SEND OTP
            # -------------------------------------------------

            st.divider()
            st.subheader("Step 2: Send Email OTP")

            with st.form("deletion_send_otp_form"):
                deletion_password_send = st.text_input(
                    "Confirm account password",
                    type="password",
                    key="deletion_password_send_input",
                )

                send_deletion_otp = st.form_submit_button(
                    "Send OTP",
                    use_container_width=True,
                )

            if send_deletion_otp:
                if not deletion_password_send:
                    st.error("Enter your current password.")
                else:
                    with st.spinner("Verifying password and sending OTP..."):
                        success, result = call_deletion_otp(
                            "send",
                            {"password": deletion_password_send},
                        )

                    if success and result.get("challenge_id"):
                        st.session_state["deletion_challenge_id"] = (
                            result["challenge_id"]
                        )
                        st.session_state["deletion_challenge_expires_at"] = (
                            datetime.now().timestamp() + 180
                        )
                        st.success("OTP sent to your registered email.")
                        st.info("The OTP expires in 3 minutes.")
                    else:
                        st.error(
                            result.get("error", "Could not send the OTP.")
                        )

        # -----------------------------------------------------
        # STAGE 3 — VERIFY OTP AND CREATE REQUEST
        # -----------------------------------------------------

        challenge_id = st.session_state.get("deletion_challenge_id")
        expires_at = st.session_state.get("deletion_challenge_expires_at")

        if challenge_id and (
            not expires_at or datetime.now().timestamp() >= expires_at
        ):
            st.session_state.pop("deletion_challenge_id", None)
            st.session_state.pop("deletion_challenge_expires_at", None)
            challenge_id = None
            st.warning("OTP expired. Please request a new OTP.")

        if password_verified and challenge_id:
            st.divider()
            st.subheader("Step 3: Verify Deletion OTP")

            with st.form("deletion_verify_otp_form"):
                deletion_otp = st.text_input(
                    "Six-digit email OTP",
                    max_chars=6,
                ).strip()

                deletion_note = st.text_area(
                    "Optional reason for deletion",
                    max_chars=1000,
                )

                verify_deletion_otp = st.form_submit_button(
                    "Verify OTP",
                    use_container_width=True,
                )

            if verify_deletion_otp:
                if not re.fullmatch(r"[0-9]{6}", deletion_otp):
                    st.error("Enter a valid six-digit OTP.")
                else:
                    with st.spinner("Verifying OTP..."):
                        success, result = call_deletion_otp(
                            "verify",
                            {
                                "challenge_id": challenge_id,
                                "otp": deletion_otp,
                                "user_note": deletion_note,
                            },
                        )

                    if success:
                        returned_request_id = result.get("request_id")

                        try:
                            returned_request_id = str(
                                uuid.UUID(str(returned_request_id))
                            )
                        except (ValueError, TypeError, AttributeError):
                            returned_request_id = None

                        st.session_state.pop("deletion_challenge_id", None)
                        st.session_state.pop(
                            "deletion_challenge_expires_at", None
                        )

                        if returned_request_id:
                            st.session_state[
                                "deletion_pending_request_id"
                            ] = returned_request_id
                            st.session_state[
                                "deletion_pending_request_user"
                            ] = current_user_id
                            st.session_state[
                                "deletion_processing_attempted"
                            ] = False

                            st.success(
                                "OTP verified. Your deletion request is ready "
                                "for your final confirmation."
                            )
                        else:
                            st.error(
                                "OTP verification succeeded, but the server "
                                "did not return a valid request ID. No deletion "
                                "processing was started. Check the backend response."
                            )
                    else:
                        st.error(
                            result.get("error", "OTP verification failed.")
                        )

        # -----------------------------------------------------
        # STAGE 4 — EXPLICIT PERMANENT-DELETION CONFIRMATION
        # -----------------------------------------------------

        pending_request_id = st.session_state.get(
            "deletion_pending_request_id"
        )
        pending_request_user = st.session_state.get(
            "deletion_pending_request_user"
        )

        if (
            pending_request_id
            and pending_request_user == current_user_id
        ):
            st.divider()
            st.subheader("Step 4: Confirm Permanent Deletion")

            st.warning(
                "This is the final step. Once processing succeeds, "
                "your account and eligible data cannot be recovered."
            )

            permanent_confirmation = st.checkbox(
                "I understand that I am permanently deleting my ParchiPay account.",
                key="deletion_permanent_confirmation",
            )

            processing_already_attempted = st.session_state.get(
                "deletion_processing_attempted", False
            )

            if processing_already_attempted:
                st.error(
                    "A processing attempt has already been made. "
                    "Do not retry automatically. Check the deletion audit "
                    "and processing outcome first."
                )
            else:
                if st.button(
                    "Permanently Delete My Account",
                    type="primary",
                    use_container_width=True,
                    disabled=not permanent_confirmation,
                    key="confirm_permanent_account_deletion",
                ):
                    # Set this before the network request to prevent accidental
                    # duplicate processing on a rerun or uncertain timeout.
                    st.session_state[
                        "deletion_processing_attempted"
                    ] = True

                    with st.spinner(
                        "Processing account deletion. Please do not close this page..."
                    ):
                        deletion_success, deletion_result = (
                            call_deletion_process(pending_request_id)
                        )

                    if deletion_success:
                        # Auth deletion has already been confirmed by the
                        # Edge Function after successful database cleanup.
                        st.session_state["account_deletion_completed"] = True

                        for key in (
                            "auth_user_id",
                            "auth_email",
                            "pending_signup_email",
                            "deletion_password_verified_user",
                            "deletion_password_verified_expires_at",
                            "deletion_challenge_id",
                            "deletion_challenge_expires_at",
                            "deletion_pending_request_id",
                            "deletion_pending_request_user",
                            "deletion_processing_attempted",
                            "deletion_permanent_confirmation",
                        ):
                            st.session_state.pop(key, None)

                        try:
                            supabase.auth.sign_out()
                        except Exception:
                            # The Auth account may already have been deleted.
                            pass

                        st.rerun()

                    else:
                        st.error(
                            deletion_result.get(
                                "error",
                                "Deletion completion could not be confirmed."
                            )
                        )
                        st.warning(
                            "Do not submit another processing request. "
                            "Check the deletion request's status and audit "
                            "before any recovery action."
                        )

        elif pending_request_id:
            st.warning(
                "This pending deletion request belongs to another account "
                "session and cannot be processed here."
            )


# Show confirmation after the deleted account has been signed out.
if st.session_state.pop("account_deletion_completed", False):
    st.success(
        "Your ParchiPay account deletion has been completed successfully."
    )


# =========================================================
# HEADER
# =========================================================

try:
    st.image("ParchiPay Web Icon.png", width=200)
except Exception:
    pass

st.title("ParchiPay")
st.caption(
    "Instant WhatsApp bills & coaching fee receipts "
    "with UPI pay links — by DigiNebula."
)
st.divider()


# =========================================================
# RECEIPT MODE AND COMMON STATE
# =========================================================

mode = st.radio(
    "Select Receipt Type",
    ["🛒 Shop / Order Bill", "🎓 Coaching / Tuition Fee"],
    horizontal=True,
)
is_shop = mode == "🛒 Shop / Order Bill"
mode_key = "shop" if is_shop else "coaching"
saved_business_profile = load_business_profile(mode_key)
apply_business_profile_defaults(mode_key, saved_business_profile)
reference = new_reference(mode_key)
today = datetime.now().strftime("%d %b %Y")

lines = []
gst_enabled = False
gst_valid = True
same_state = True
gst_profile = None
pay_amount = ZERO
paid_record = ZERO
due_record = ZERO
business_display = ""
person_display = ""
batch_period_display = ""
upi = ""
cust_phone = ""
receipt_valid = False


# =========================================================
# SHOP / ORDER BILL
# =========================================================

if is_shop:
    st.subheader("Business Details")
    c1, c2 = st.columns(2)

    with c1:
        shop = st.text_input("Shop / Business Name", key="shop_business_name", placeholder="e.g. Sharma Kirana Store")
        owner_name = st.text_input("Owner Name", key="shop_owner_name")
        cust_name = st.text_input("Customer Name (Optional)")
    with c2:
        upi = st.text_input("Your UPI ID (Optional)", key="shop_upi_id", placeholder="e.g. 9876543210@upi")
        business_phone = st.text_input("Business Phone (Optional)", key="shop_business_phone")
        cust_phone = st.text_input("Customer WhatsApp (10 digits)")
    business_address = st.text_area("Business Address (Optional)", key="shop_business_address", height=68)

    business_display = shop.strip() or "My Store"
    person_display = cust_name.strip()

    st.divider()
    gst_profile = add_gst_profile("shop", "GST & Document Settings — Shop")
    render_save_business_profile(
        "shop", owner_name, shop, business_phone, upi
    )
    profile_registered = gst_profile["status"] != "Not GST registered"
    ordinary_receipt_only = False
    if profile_registered:
        ordinary_receipt_only = st.checkbox(
            "Create an ordinary receipt only (do not issue a GST document or charge GST)",
            key="shop_ordinary_receipt_only",
            help="Use this when you only need proof of payment. This does not replace a required GST invoice or bill of supply.",
        )
    registered = profile_registered and not ordinary_receipt_only
    regular_taxable = (
        registered
        and gst_profile["status"] == "Regular GST registration"
        and gst_profile.get("supply_type") == "Taxable supply"
    )
    gst_enabled = regular_taxable
    if ordinary_receipt_only:
        gst_profile["document_type"] = "Ordinary Payment Receipt (No GST)"
    same_state = gst_profile["same_state"]

    if registered and gst_profile["status"] == "Regular GST registration":
        price_type = st.radio(
            "Product price type",
            ["GST Exclusive", "GST Inclusive"],
            horizontal=True,
            key="shop_price_type",
        )
        gst_inclusive = price_type == "GST Inclusive"
    else:
        gst_inclusive = False

    st.divider()
    st.subheader("Items")
    if "shop_rows" not in st.session_state:
        st.session_state.shop_rows = 1

    items = []
    item_validation_errors = []
    for i in range(st.session_state.shop_rows):
        st.markdown(f"**Item {i + 1}**")
        c1, c2, c3 = st.columns([3, 1, 2])
        with c1:
            name = st.text_input("Item / Service Name", key=f"shop_name_{i}")
        with c2:
            qty = st.number_input(
                "Quantity", min_value=1, value=1, step=1, key=f"shop_qty_{i}"
            )
        with c3:
            price = st.number_input(
                "Unit Price (₹)", min_value=0.0, value=0.0,
                step=1.0, key=f"shop_price_{i}"
            )

        hsn_sac = ""
        rate = Decimal("0")
        override_reason = ""
        override_confirmed = True
        is_custom_rate = False

        if regular_taxable:
            hsn_sac = st.text_input(
                "HSN / SAC code",
                key=f"shop_hsn_{i}",
                placeholder="Enter the applicable HSN/SAC",
            ).strip()
            rate, override_reason, override_confirmed, is_custom_rate = (
                select_item_gst_rate("shop", i)
            )
            if not hsn_sac:
                item_validation_errors.append(f"Item {i + 1}: HSN/SAC is required.")
            if is_custom_rate and (not override_reason or not override_confirmed):
                item_validation_errors.append(
                    f"Item {i + 1}: custom rate needs a reason and verification confirmation."
                )
        elif registered:
            hsn_sac = st.text_input(
                "HSN / SAC code (where applicable)",
                key=f"shop_hsn_{i}",
            ).strip()

        if name.strip():
            raw_amount = money(Decimal(str(price)) * Decimal(str(qty)))
            if regular_taxable:
                result = calculate_gst(raw_amount, rate, gst_inclusive)
            else:
                result = no_gst_result(raw_amount)

            items.append({
                "name": name.strip(),
                "qty": qty,
                "price": money(price),
                "hsn_sac": hsn_sac,
                "rate": rate,
                "custom_rate": is_custom_rate,
                "override_reason": override_reason,
                "result": result,
            })
        st.divider()

    c1, c2 = st.columns(2)
    with c1:
        if st.button("+ Add Another Item", use_container_width=True):
            st.session_state.shop_rows += 1
            st.rerun()
    with c2:
        if st.button(
            "− Remove Last Item",
            disabled=st.session_state.shop_rows <= 1,
            use_container_width=True,
        ):
            last = st.session_state.shop_rows - 1
            for prefix in ("shop_name_", "shop_qty_", "shop_price_", "shop_hsn_",
                           "shop_rate_choice_", "shop_custom_rate_",
                           "shop_custom_reason_", "shop_custom_confirm_"):
                st.session_state.pop(f"{prefix}{last}", None)
            st.session_state.shop_rows -= 1
            st.rerun()

    subtotal = sum((x["result"]["base"] for x in items), ZERO)
    total_gst = sum((x["result"]["tax"] for x in items), ZERO)
    grand_total = sum((x["result"]["total"] for x in items), ZERO)
    total_cgst = sum((x["result"]["cgst"] for x in items), ZERO)
    total_sgst = sum((x["result"]["sgst"] for x in items), ZERO)

    st.subheader("Bill Summary")
    st.metric("Taxable Subtotal" if gst_enabled else "Subtotal", rupees(subtotal))
    if gst_enabled:
        st.metric("Total GST", rupees(total_gst))
        if same_state:
            c1, c2 = st.columns(2)
            c1.metric("CGST", rupees(total_cgst))
            c2.metric("SGST", rupees(total_sgst))
        else:
            st.metric("IGST", rupees(total_gst))
    st.metric("Grand Total", rupees(grand_total))

    st.subheader("Payment Details")
    if "shop_amount_paid_now" in st.session_state:
        st.session_state["shop_amount_paid_now"] = min(
            max(float(st.session_state["shop_amount_paid_now"]), 0.0),
            float(grand_total),
        )
    paid_input = st.number_input(
        "Amount Paid Now (₹)",
        min_value=0.0,
        max_value=float(grand_total),
        value=0.0,
        step=1.0,
        key="shop_amount_paid_now",
        help="Enter the amount the customer has actually paid. The remaining balance is calculated automatically.",
    )
    paid_record = money(paid_input)
    due_record = money(max(ZERO, grand_total - paid_record))

    # Keep shared PDF fields defined for Shop and Coaching modes.
    # Shop item GST is already calculated per item; these payment-level
    # values are only used by the shared PDF payload and are not a tax split.
    paid_result = no_gst_result(paid_record)
    due_result = no_gst_result(due_record)
    paid_final = paid_record
    due_final = due_record

    st.metric("Amount Paid", rupees(paid_record))
    st.metric("Balance Due", rupees(due_record))

    pay_amount = due_record

    lines = [
        f"*{business_display.upper()}*",
        *([f"Owner: {owner_name.strip()}"] if owner_name.strip() else []),
        *([f"Business Address: {business_address.strip()}"] if business_address.strip() else []),
        *([f"Business Phone: {business_phone.strip()}"] if business_phone.strip() else []),
        f"Document: {gst_profile['document_type']}",
        f"Document No: {gst_profile['invoice_number'] or 'Internal reference only'}",
        f"Receipt Reference: {reference}",
        f"Date: {today}",
    ]
    if registered:
        lines.extend([
            f"GSTIN: {gst_profile['gstin']}",
            f"Supplier Address: {gst_profile['supplier_address']}",
            f"Business State: {gst_profile['supplier_state']}",
            f"Place of Supply: {gst_profile['place_state']}",
        ])
        if gst_profile["customer_address"]:
            lines.append(f"Customer Address: {gst_profile['customer_address']}")
        if gst_profile["customer_gstin"]:
            lines.append(f"Customer GSTIN: {gst_profile['customer_gstin']}")
    if person_display:
        lines.append(f"Customer: {person_display}")

    lines.extend(["------------------------", "*ITEM DETAILS*"])
    if items:
        for index, item in enumerate(items, 1):
            result = item["result"]
            lines.append(f"\n{index}. {item['name']}")
            lines.append(f"HSN/SAC: {item['hsn_sac'] or 'Not entered'}")
            lines.append(f"Qty: {item['qty']} × {rupees(item['price'])}")
            if gst_enabled:
                lines.append(f"GST Rate: {display_rate(item['rate'])}")
                if item["custom_rate"]:
                    lines.append(f"Custom-rate verification note: {item['override_reason']}")
                lines.append(f"Taxable Amount: {rupees(result['base'])}")
                lines.extend(tax_breakup_lines(result, item["rate"], same_state))
                lines.append(f"Item GST: {rupees(result['tax'])}")
            lines.append(f"Item Total: {rupees(result['total'])}")
    else:
        lines.append("(Add at least one item above)")

    lines.extend(["------------------------", f"Subtotal / Taxable Value: {rupees(subtotal)}"])
    if gst_enabled:
        lines.append(f"Total GST: {rupees(total_gst)}")
        if same_state:
            lines.append(f"Total CGST: {rupees(total_cgst)}")
            lines.append(f"Total SGST: {rupees(total_sgst)}")
        else:
            lines.append(f"Total IGST: {rupees(total_gst)}")
    lines.extend([
        f"*GRAND TOTAL: {rupees(grand_total)}*",
        f"Amount Paid: {rupees(paid_record)}",
        f"Balance Due: {rupees(due_record)}",
    ])
    if grand_total > ZERO and due_record == ZERO:
        lines.append("Status: *PAID IN FULL*")
    elif paid_record > ZERO and due_record > ZERO:
        lines.append("Status: *PARTIALLY PAID*")
    elif due_record > ZERO:
        lines.append("Status: *PAYMENT DUE*")
    else:
        lines.append("Status: *DRAFT*")


# =========================================================
# COACHING / TUITION FEE
# =========================================================

else:
    st.subheader("Institute Details")
    c1, c2 = st.columns(2)
    with c1:
        institute = st.text_input("Coaching / Tutor Name", key="coaching_business_name", placeholder="e.g. Apex Classes")
        owner_name = st.text_input("Owner / Tutor Name", key="coaching_owner_name")
        student_name = st.text_input("Student Name")
        batch_name = st.text_input("Class / Batch")
    with c2:
        upi = st.text_input("Your UPI ID (Optional)", key="coaching_upi_id", placeholder="e.g. 9876543210@upi")
        business_phone = st.text_input("Institute Phone (Optional)", key="coaching_business_phone")
        cust_phone = st.text_input("Student / Parent WhatsApp (10 digits)")
        fee_month = st.text_input("Fee Month / Term", value=datetime.now().strftime("%B %Y"))
    business_address = st.text_area("Institute Address (Optional)", key="coaching_business_address", height=68)

    business_display = institute.strip() or "Coaching Institute"
    person_display = student_name.strip()
    batch_period_display = f"{batch_name.strip()} | {fee_month.strip()}".strip(" |")

    st.divider()
    gst_profile = add_gst_profile("coaching", "GST & Document Settings — Coaching")
    render_save_business_profile(
        "coaching", owner_name, institute, business_phone, upi
    )
    profile_registered = gst_profile["status"] != "Not GST registered"
    ordinary_receipt_only = False
    if profile_registered:
        ordinary_receipt_only = st.checkbox(
            "Create an ordinary receipt only (do not issue a GST document or charge GST)",
            key="coaching_ordinary_receipt_only",
            help="Use this when you only need proof of payment. This does not replace a required GST invoice or bill of supply.",
        )
    registered = profile_registered and not ordinary_receipt_only
    regular_taxable = (
        registered
        and gst_profile["status"] == "Regular GST registration"
        and gst_profile.get("supply_type") == "Taxable supply"
    )
    gst_enabled = regular_taxable
    if ordinary_receipt_only:
        gst_profile["document_type"] = "Ordinary Payment Receipt (No GST)"
    same_state = gst_profile["same_state"]

    rate = Decimal("0")
    custom_reason = ""
    custom_confirmed = True
    custom_rate = False
    sac = ""
    gst_inclusive = False

    if regular_taxable:
        sac = st.text_input("Applicable SAC code", key="coaching_sac").strip()
        rate, custom_reason, custom_confirmed, custom_rate = (
            select_item_gst_rate("coaching", 0)
        )
        price_type = st.radio(
            "Fee amount type",
            ["GST Exclusive", "GST Inclusive"],
            horizontal=True,
            key="coaching_price_type",
        )
        gst_inclusive = price_type == "GST Inclusive"
        st.warning(
            "Coaching, tuition and educational services may have different GST "
            "treatments. Confirm the exact service classification, exemption "
            "eligibility, SAC and rate before issuing a GST document."
        )

    st.divider()
    st.subheader("Fee Details")
    c1, c2 = st.columns(2)
    with c1:
        paid_amt = st.number_input("Amount Paid Now (₹)", min_value=0.0, value=0.0, step=100.0)
    with c2:
        due_amt = st.number_input("Pending Fee Amount (₹)", min_value=0.0, value=0.0, step=100.0)

    paid_result = (
        calculate_gst(paid_amt, rate, gst_inclusive)
        if regular_taxable else no_gst_result(paid_amt)
    )
    due_result = (
        calculate_gst(due_amt, rate, gst_inclusive)
        if regular_taxable else no_gst_result(due_amt)
    )

    paid_final = paid_result["total"]
    due_final = due_result["total"]
    total_fee = paid_final + due_final
    total_taxable = paid_result["base"] + due_result["base"]
    total_gst = paid_result["tax"] + due_result["tax"]
    total_cgst = paid_result["cgst"] + due_result["cgst"]
    total_sgst = paid_result["sgst"] + due_result["sgst"]

    st.subheader("Fee Summary")
    st.metric("Total Fee", rupees(total_fee))
    st.metric("Amount Paid", rupees(paid_final))
    st.metric("Pending Balance", rupees(due_final))
    if gst_enabled:
        st.metric("Taxable Fee", rupees(total_taxable))
        st.metric("Total GST", rupees(total_gst))
        if same_state:
            c1, c2 = st.columns(2)
            c1.metric("CGST", rupees(total_cgst))
            c2.metric("SGST", rupees(total_sgst))
        else:
            st.metric("IGST", rupees(total_gst))

    pay_amount = due_final
    paid_record = paid_final
    due_record = due_final

    lines = [
        f"*{business_display.upper()} — FEE DOCUMENT*",
        *([f"Owner / Tutor: {owner_name.strip()}"] if owner_name.strip() else []),
        *([f"Institute Address: {business_address.strip()}"] if business_address.strip() else []),
        *([f"Institute Phone: {business_phone.strip()}"] if business_phone.strip() else []),
        f"Document: {gst_profile['document_type']}",
        f"Document No: {gst_profile['invoice_number'] or 'Internal reference only'}",
        f"Receipt Reference: {reference}",
        f"Date: {today}",
    ]
    if registered:
        lines.extend([
            f"GSTIN: {gst_profile['gstin']}",
            f"Supplier Address: {gst_profile['supplier_address']}",
            f"Institute State: {gst_profile['supplier_state']}",
            f"Place of Supply: {gst_profile['place_state']}",
        ])
        if gst_profile["customer_address"]:
            lines.append(f"Student / Customer Address: {gst_profile['customer_address']}")
        if gst_profile["customer_gstin"]:
            lines.append(f"Customer GSTIN: {gst_profile['customer_gstin']}")
    if person_display:
        lines.append(f"Student: {person_display}")
    if batch_name.strip():
        lines.append(f"Batch: {batch_name.strip()}")
    if fee_month.strip():
        lines.append(f"Period: {fee_month.strip()}")

    lines.append("------------------------")
    if gst_enabled:
        lines.extend([
            f"SAC: {sac or 'Not entered'}",
            f"GST Rate: {display_rate(rate)}",
        ])
        if custom_rate:
            lines.append(f"Custom-rate verification note: {custom_reason}")
        lines.extend(["*PAID AMOUNT TAX BREAKUP*", f"Taxable Value: {rupees(paid_result['base'])}"])
        lines.extend(tax_breakup_lines(paid_result, rate, same_state))
        lines.append(f"GST on paid amount: {rupees(paid_result['tax'])}")
        lines.append(f"*Paid Including GST: {rupees(paid_final)}*")
        lines.extend(["", "*PENDING AMOUNT TAX BREAKUP*", f"Taxable Value: {rupees(due_result['base'])}"])
        lines.extend(tax_breakup_lines(due_result, rate, same_state))
        lines.append(f"GST on pending amount: {rupees(due_result['tax'])}")
        lines.append(f"*Pending Including GST: {rupees(due_final)}*")
        lines.append(f"Total GST: {rupees(total_gst)}")
    else:
        lines.append(f"Paid: {rupees(paid_final)}")
        lines.append(f"Pending Due: {rupees(due_final)}")

    lines.extend(["------------------------", f"*TOTAL FEE: {rupees(total_fee)}*"])
    if due_final == ZERO and total_fee > ZERO:
        lines.append("Status: *PAID IN FULL*")
    elif due_final > ZERO:
        lines.append("Status: *PARTIALLY PAID*")
    else:
        lines.append("Status: *NO PAYMENT RECORDED*")

    if regular_taxable and (not sac or (custom_rate and (not custom_reason or not custom_confirmed))):
        gst_profile["errors"].append(
            "Enter SAC and complete custom-rate verification, if applicable."
        )
        gst_profile["valid"] = False
    if regular_taxable and not gst_profile["review_checks"].get("classification"):
        gst_profile["review_pending"].append("classification")
    if regular_taxable and not gst_profile["review_checks"].get("rate"):
        gst_profile["review_pending"].append("rate")



# =========================================================
# PAYMENT LINK + SMART WHATSAPP MESSAGE
# =========================================================

upi_link = ""

if upi.strip() and pay_amount > ZERO:
    upi_link = (
        "upi://pay?"
        f"pa={urllib.parse.quote(upi.strip(), safe='@')}"
        f"&pn={urllib.parse.quote(business_display)}"
        f"&am={pay_amount:.2f}"
        "&cu=INR"
    )

# Build the main invoice text.
if upi_link:
    lines.append(
        f"\n💳 Pay Outstanding Amount via UPI:\n{upi_link}"
    )

lines.append("\nMade with ParchiPay by DigiNebula")

bill_text = "\n".join(lines)

# Build a separate WhatsApp payment message.
if pay_amount > ZERO:
    if is_shop:
        thank_you = f"Thank you for shopping with {business_display}!"
        payment_request = (
            "Kindly complete your pending payment at your convenience."
        )
        closing = "We appreciate your business!"
    else:
        thank_you = f"Thank you for choosing {business_display}!"
        payment_request = (
            "Kindly clear the pending fee at your convenience."
        )
        closing = "Thank you for trusting us with your learning journey!"

    if upi_link:
        whatsapp_payment_message = (
            f"{thank_you}\n\n"
            f"Payment Summary\n"
            f"Amount Paid: {rupees(paid_record)}\n"
            f"Amount Due: {rupees(due_record)}\n\n"
            f"{payment_request}\n\n"
            f"UPI ID: {upi.strip()}\n"
            f"Tap to pay: {upi_link}\n\n"
            f"{closing}"
        )
    else:
        whatsapp_payment_message = (
            f"{thank_you}\n\n"
            f"Payment Summary\n"
            f"Amount Paid: {rupees(paid_record)}\n"
            f"Amount Due: {rupees(due_record)}\n\n"
            f"{payment_request}\n"
            "Please contact the business for payment details.\n\n"
            f"{closing}"
        )
else:
    if is_shop:
        thank_you = f"Thank you for shopping with {business_display}!"
    else:
        thank_you = f"Thank you for choosing {business_display}!"

    whatsapp_payment_message = (
        f"{thank_you}\n\n"
        f"Amount Paid: {rupees(paid_record)}\n"
        f"Amount Due: {rupees(due_record)}\n\n"
        "We appreciate your trust!"
    )

# Keep the invoice and payment message together for the WhatsApp text link.
whatsapp_bill_text = (
    bill_text
    + "\n\n------------------------\n"
    + "*PAYMENT MESSAGE*\n"
    + whatsapp_payment_message
)


# =========================================================
# REVIEW MODE: VALIDATION, STATUS AND PREVIEW
# =========================================================

amount_valid = (paid_record + due_record) > ZERO
items_valid = (not is_shop) or (len(items) > 0)

# Hard errors block GST documents. User review confirmations are handled
# separately as Pending Review. No checkbox is treated as an external verification.
gst_hard_errors = list(gst_profile.get("errors", []))
if is_shop and regular_taxable:
    gst_hard_errors.extend(item_validation_errors)
elif not is_shop and regular_taxable:
    if custom_rate and (not custom_reason or not custom_confirmed):
        gst_hard_errors.append(
            "Custom GST rate needs a reason and independent verification confirmation."
        )

# For ordinary receipts, GST profile checks do not prevent sending a plain
# payment receipt. For GST documents, they determine Ready / Pending / Blocked.
if not amount_valid or not items_valid:
    document_status = "Blocked"
    status_reason = "Add the required item or payment amount before creating the document."
elif ordinary_receipt_only or gst_profile["status"] == "Not GST registered":
    document_status = "Ready"
    status_reason = "Ordinary non-GST receipt; no GST has been charged."
else:
    if gst_hard_errors:
        document_status = "Blocked"
        status_reason = "Correct the critical GST/document errors before issuing this document."
    elif gst_profile.get("review_pending"):
        document_status = "Pending Review"
        status_reason = "One or more GST compliance checks still need confirmation."
    else:
        document_status = "Ready"
        status_reason = "All required user review confirmations are complete."

# A GST document is sendable only when its review status is Ready.
# Ordinary non-GST receipts remain usable even if the GST profile has not passed.
receipt_valid = amount_valid and items_valid and (
    ordinary_receipt_only
    or gst_profile["status"] == "Not GST registered"
    or document_status == "Ready"
)

# Keep the review result inside the saved WhatsApp text / history record.
bill_text += (
    f"\n\nParchiPay Review Status: {document_status}"
    f"\nReview Note: {status_reason}"
)

if not amount_valid:
    st.info("Add at least one item or enter a fee amount greater than zero.")
if is_shop and not items_valid:
    st.info("Add at least one named item.")

st.divider()
st.subheader("GST Compliance Review")

if document_status == "Ready":
    st.success(f"Status: {document_status} — {status_reason}")
elif document_status == "Pending Review":
    st.warning(f"Status: {document_status} — {status_reason}")
    st.write("Pending checks:")
    for check in gst_profile.get("review_pending", []):
        st.write(f"- {check.replace('_', ' ').title()}")
elif document_status == "Blocked":
    st.error(f"Status: {document_status} — {status_reason}")
    for error in gst_hard_errors:
        st.write(f"- {error}")

st.caption(
    "Review Mode is a workflow safeguard, not a legal certification. "
    "ParchiPay does not currently perform live GSTIN verification, automatically "
    "classify HSN/SAC, determine exemption eligibility, validate the legally "
    "applicable rate or place of supply, or independently reserve statutory "
    "invoice numbers. User confirmations are not substitutes for official checks."
)

st.divider()
st.subheader("Invoice / Receipt Preview")
st.caption("This is a formatted document preview. GST Review Mode still determines whether a GST document can be issued.")

def invoice_escape(value):
    return html_lib.escape(str(value if value is not None else ""))

def invoice_row(label, value):
    if value in (None, ""):
        return ""
    return (
        '<div class="pp-detail"><span>' + invoice_escape(label) +
        '</span><strong>' + invoice_escape(value) + '</strong></div>'
    )

invoice_number_display = gst_profile.get("invoice_number") or reference
document_title = gst_profile.get("document_type", "Payment Receipt")
customer_label = "Student / Customer" if not is_shop else "Bill To"
invoice_details = (
    invoice_row("Document No.", invoice_number_display) +
    invoice_row("Receipt Reference", reference) +
    invoice_row("Date", today) +
    invoice_row(customer_label, person_display) +
    invoice_row("Batch / Class", batch_name.strip() if not is_shop else "") +
    invoice_row("Period", fee_month.strip() if not is_shop else "") +
    invoice_row("Customer Address", gst_profile.get("customer_address")) +
    invoice_row("Customer GSTIN", gst_profile.get("customer_gstin"))
)

supplier_details = (
    invoice_row("Business Name", business_display) +
    invoice_row("Owner / Tutor", owner_name.strip()) +
    invoice_row("GSTIN", gst_profile.get("gstin")) +
    invoice_row("Business Address", business_address.strip() or gst_profile.get("supplier_address")) +
    invoice_row("Business Phone", business_phone.strip()) +
    invoice_row("Business State", gst_profile.get("supplier_state")) +
    invoice_row("Place of Supply", gst_profile.get("place_state")) +
    invoice_row("UPI ID", upi.strip())
)
if not supplier_details:
    supplier_details = invoice_row("Supplier Information", "Not provided")

table_rows = []
if is_shop:
    for index, item in enumerate(items, 1):
        result = item["result"]
        table_rows.append(
            "<tr>"
            f"<td>{index}</td>"
            f"<td>{invoice_escape(item['name'])}"
            f"<small>HSN/SAC: {invoice_escape(item.get('hsn_sac') or '—')}</small></td>"
            f"<td class='num'>{invoice_escape(item['qty'])}</td>"
            f"<td class='num'>{invoice_escape(rupees(item['price']))}</td>"
            f"<td class='num'>{invoice_escape(rupees(result['base']))}</td>"
            f"<td class='num'>{invoice_escape(rupees(result['tax']))}</td>"
            f"<td class='num'>{invoice_escape(rupees(result['total']))}</td>"
            "</tr>"
        )
else:
    table_rows.append(
        "<tr><td>1</td><td>Fee payment"
        f"<small>{invoice_escape(batch_name.strip())}</small></td>"
        "<td class='num'>—</td><td class='num'>—</td>"
        f"<td class='num'>{invoice_escape(rupees(paid_result['base']))}</td>"
        f"<td class='num'>{invoice_escape(rupees(paid_result['tax']))}</td>"
        f"<td class='num'>{invoice_escape(rupees(paid_final))}</td></tr>"
    )
    if due_final > ZERO:
        table_rows.append(
            "<tr><td>2</td><td>Pending fee balance"
            f"<small>{invoice_escape(fee_month.strip())}</small></td>"
            "<td class='num'>—</td><td class='num'>—</td>"
            f"<td class='num'>{invoice_escape(rupees(due_result['base']))}</td>"
            f"<td class='num'>{invoice_escape(rupees(due_result['tax']))}</td>"
            f"<td class='num'>{invoice_escape(rupees(due_final))}</td></tr>"
        )

if not table_rows:
    table_rows.append("<tr><td colspan='7' class='empty'>Add an item or fee amount to preview the document.</td></tr>")

subtotal_value = subtotal if is_shop else total_taxable
grand_value = grand_total if is_shop else total_fee
paid_value = paid_record
due_value = due_record

tax_summary = ""
if gst_enabled:
    if same_state:
        tax_summary = (
            invoice_row("CGST", rupees(total_cgst)) +
            invoice_row("SGST", rupees(total_sgst))
        )
    else:
        tax_summary = invoice_row("IGST", rupees(total_gst))
    tax_summary += invoice_row("Total GST", rupees(total_gst))

# Keep all dynamically generated totals markup together. Separate indented
# HTML fragments inside st.markdown can be interpreted as a Markdown code block.
totals_html = "".join([
    '<div class="pp-total-line"><span>Subtotal / Taxable Value</span><strong>' +
    invoice_escape(rupees(subtotal_value)) + '</strong></div>',
    tax_summary,
    invoice_row("Amount Paid", rupees(paid_value)),
    invoice_row("Balance Due", rupees(due_value)),
    '<div class="pp-total-line pp-grand"><span>' +
    invoice_escape("Grand Total" if is_shop else "Total Fee") +
    '</span><strong>' + invoice_escape(rupees(grand_value)) +
    '</strong></div>'
])

# Payment status must reflect the actual paid and outstanding amounts
# for both Shop bills and Coaching receipts.
if grand_value > ZERO and due_value <= ZERO and paid_value > ZERO:
    status_text = "PAID IN FULL"
elif paid_value > ZERO and due_value > ZERO:
    status_text = "PARTIALLY PAID"
elif due_value > ZERO and paid_value <= ZERO:
    status_text = "PAYMENT DUE"
else:
    status_text = "DRAFT"

invoice_html = f"""
<div class="pp-invoice">
  <style>
    .pp-invoice {{ background:#fff; color:#172033; border:1px solid #dce2ea;
      border-radius:12px; padding:42px 30px 30px; max-width:850px; margin:0 auto;
      font-family:Arial,Helvetica,sans-serif; box-shadow:0 4px 18px rgba(15,23,42,.06); }}
    .pp-invoice * {{ box-sizing:border-box; }}
    .pp-top {{ display:flex; justify-content:space-between; gap:20px;
      align-items:flex-start; border-bottom:2px solid #1e293b; padding-bottom:20px; }}
    .pp-brand {{ font-size:25px; font-weight:800; letter-spacing:.3px; }}
    .pp-kind {{ color:#64748b; font-size:12px; margin-top:5px; }}
    .pp-doc {{ text-align:right; }}
    .pp-doc h2 {{ margin:0; font-size:22px; color:#0f172a; }}
    .pp-doc div {{ margin-top:6px; color:#475569; font-size:12px; }}
    .pp-section {{ margin-top:22px; }}
    .pp-section h3 {{ font-size:12px; color:#64748b; text-transform:uppercase;
      letter-spacing:1px; margin:0 0 9px; }}
    .pp-details {{ display:grid; grid-template-columns:1fr 1fr; gap:0 24px; }}
    .pp-detail {{ display:flex; justify-content:space-between; gap:12px;
      padding:7px 0; border-bottom:1px solid #edf0f4; font-size:12px; }}
    .pp-detail span {{ color:#64748b; }}
    .pp-detail strong {{ color:#172033; text-align:right; overflow-wrap:anywhere; }}
    .pp-invoice table {{ width:100%; border-collapse:collapse; margin-top:12px; font-size:12px; }}
    .pp-invoice th {{ background:#f1f5f9; color:#334155; text-align:left;
      padding:10px 8px; border-bottom:1px solid #cbd5e1; }}
    .pp-invoice td {{ padding:11px 8px; border-bottom:1px solid #e8edf2; vertical-align:top; }}
    .pp-invoice td small {{ display:block; color:#64748b; margin-top:4px; }}
    .pp-invoice .num {{ text-align:right; white-space:nowrap; }}
    .pp-invoice .empty {{ text-align:center; color:#64748b; padding:22px; }}
    .pp-bottom {{ display:flex; justify-content:flex-end; margin-top:18px; }}
    .pp-totals {{ width:min(100%,360px); }}
    .pp-total-line {{ display:flex; justify-content:space-between; gap:20px;
      padding:6px 0; color:#475569; font-size:13px; }}
    .pp-grand {{ border-top:2px solid #1e293b; margin-top:7px; padding-top:12px;
      color:#0f172a; font-size:17px; font-weight:800; }}
    .pp-status {{ display:inline-block; margin-top:18px; padding:8px 12px;
      background:#eff6ff; color:#1d4ed8; border-radius:6px; font-size:11px;
      font-weight:700; letter-spacing:.5px; }}
    .pp-footer {{ border-top:1px solid #e2e8f0; margin-top:25px; padding-top:13px;
      color:#94a3b8; font-size:10px; text-align:center; }}
    @media (max-width:600px) {{
      .pp-invoice {{ padding:18px; }}
      .pp-top {{ flex-direction:column; }}
      .pp-doc {{ text-align:left; }}
      .pp-details {{ grid-template-columns:1fr; }}
      .pp-invoice table {{ font-size:10px; }}
      .pp-invoice th,.pp-invoice td {{ padding:7px 4px; }}
    }}
  </style>
  <div class="pp-top">
    <div>
      <div class="pp-brand">{invoice_escape(business_display)}</div>
      <div class="pp-kind">Prepared with ParchiPay by DigiNebula</div>
    </div>
    <div class="pp-doc">
      <h2>{invoice_escape(document_title)}</h2>
      <div>{invoice_escape(status_text)}</div>
    </div>
  </div>
  <div class="pp-section">
    <h3>Document Details</h3>
    <div class="pp-details">{invoice_details}</div>
  </div>
  <div class="pp-section">
    <h3>Supplier Details</h3>
    <div class="pp-details">{supplier_details or invoice_row("UPI ID", upi.strip())}</div>
  </div>
  <div class="pp-section">
    <h3>{'Item Details' if is_shop else 'Fee Details'}</h3>
    <table>
      <thead><tr>
        <th>#</th><th>Description</th><th class="num">Qty</th>
        <th class="num">Unit Price</th><th class="num">Taxable</th>
        <th class="num">GST</th><th class="num">Amount</th>
      </tr></thead>
      <tbody>{''.join(table_rows)}</tbody>
    </table>
  </div>
  <div class="pp-bottom">
    <div class="pp-totals">{totals_html}</div>
  </div>
  <div class="pp-status">{invoice_escape(status_text)}</div>
  <div class="pp-footer">Thank you. This document was created using ParchiPay by DigiNebula.</div>
</div>
"""

st.markdown(invoice_html, unsafe_allow_html=True)

# =========================================================
# PRINT INVOICE — LOGIN REQUIRED
# =========================================================

if is_authenticated:
    printable_document = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{invoice_escape(document_title)} — {invoice_escape(reference)}</title>
  <style>
    @page {{ size: A4; margin: 12mm; }}
    html, body {{ margin: 0; padding: 0; background: #fff; }}
    body {{ font-family: Arial, Helvetica, sans-serif; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    .pp-invoice {{ max-width: none !important; width: 100% !important; margin: 0 auto !important; box-shadow: none !important; border: 0 !important; border-radius: 0 !important; }}
    @media print {{ .pp-invoice {{ break-inside: avoid; }} }}
  </style>
</head>
<body>
{invoice_html}
</body>
</html>"""
    printable_b64 = base64.b64encode(
        printable_document.encode("utf-8")
    ).decode("ascii")

    components.html(
        f"""
        <div style="font-family:Arial,sans-serif;">
          <button id="pp-print-invoice" type="button" style="
            background:#0f766e;color:#fff;border:0;border-radius:8px;
            padding:11px 18px;font-size:14px;font-weight:600;cursor:pointer;">
            🖨️ Print Invoice
          </button>
          <span id="pp-print-message" style="margin-left:10px;font-size:12px;color:#64748b;"></span>
        </div>
        <script>
          const invoiceData = "{printable_b64}";
          document.getElementById("pp-print-invoice").addEventListener("click", function () {{
            const binary = atob(invoiceData);
            const bytes = Uint8Array.from(binary, character => character.charCodeAt(0));
            const html = new TextDecoder("utf-8").decode(bytes);
            const blob = new Blob([html], {{ type: "text/html;charset=utf-8" }});
            const url = URL.createObjectURL(blob);
            const printWindow = window.open(url, "_blank");
            if (!printWindow) {{
              document.getElementById("pp-print-message").textContent =
                "Allow pop-ups to open the printable invoice.";
              URL.revokeObjectURL(url);
              return;
            }}
            printWindow.addEventListener("load", function () {{
              printWindow.focus();
              setTimeout(function () {{ printWindow.print(); }}, 500);
            }}, {{ once: true }});
            setTimeout(function () {{ URL.revokeObjectURL(url); }}, 60000);
          }});
        </script>
        """,
        height=58,
        scrolling=False,
    )
else:
    if st.button(
        "🖨️ Print Invoice",
        key="guest_print_invoice",
        use_container_width=True,
    ):
        st.session_state["show_authentication_screen"] = True
        st.rerun()

if gst_profile["status"] == "Not GST registered" or ordinary_receipt_only:
    st.caption("Ordinary non-GST receipt: ParchiPay has not added GST.")
elif gst_profile["status"] == "Composition scheme":
    st.caption("Bill of Supply mode: no GST is separately charged.")
elif gst_profile.get("supply_type") == "Exempt / nil-rated / non-taxable supply":
    st.caption("Bill of Supply mode: no GST is calculated for this selected treatment.")

st.warning(
    "Before issuing a GST document, verify the transaction's legal treatment "
    "and all mandatory particulars with the official GST portal / applicable "
    "notifications and a qualified GST practitioner."
)


# =========================================================
# WHATSAPP PDF SHARING AND SAVE
# =========================================================

digits = get_phone(cust_phone)

encoded_bill = urllib.parse.quote(whatsapp_bill_text)
wa_base = "https://api.whatsapp.com/send"

wa_url = (
    f"{wa_base}?phone={digits}&text={encoded_bill}"
    if digits else f"{wa_base}?text={encoded_bill}"
)


invoice_pdf = make_invoice_pdf({
    "document_title": document_title,
    "business_display": business_display,
    "owner_name": owner_name,
    "business_phone": business_phone,
    "upi": upi,
    "gstin": gst_profile.get("gstin"),
    "business_address": business_address.strip() or gst_profile.get("supplier_address"),
    "supplier_state": gst_profile.get("supplier_state"),
    "place_state": gst_profile.get("place_state"),
    "customer_address": gst_profile.get("customer_address"),
    "customer_gstin": gst_profile.get("customer_gstin"),
    "invoice_number_display": invoice_number_display,
    "reference": reference,
    "today": today,
    "person_display": person_display,
    "batch_name": batch_name.strip() if not is_shop else "",
    "fee_month": fee_month.strip() if not is_shop else "",
    "items": items,
    "is_shop": is_shop,
    "paid_base": paid_result.get("base", ZERO),
    "paid_tax": paid_result.get("tax", ZERO),
    "paid_final": paid_final,
    "due_base": due_result.get("base", ZERO),
    "due_tax": due_result.get("tax", ZERO),
    "due_final": due_final,
    "subtotal_value": subtotal_value,
    "gst_enabled": gst_enabled,
    "same_state": same_state,
    "total_cgst": total_cgst,
    "total_sgst": total_sgst,
    "total_gst": total_gst,
    "paid_value": paid_value,
    "due_value": due_value,
    "grand_value": grand_value,
    "status_text": status_text,
    "document_status": document_status,
    "status_reason": status_reason,
})

st.divider()
st.subheader("Share Invoice PDF")
st.caption("Download the PDF, or use your device's share sheet and choose WhatsApp when file sharing is supported.")
share_col, download_col = st.columns(2)
with share_col:
    pdf_b64 = base64.b64encode(invoice_pdf).decode("ascii")

    safe_share_name = json.dumps(
        f"ParchiPay-{reference}.pdf"
    ).replace("</", "<\\/")

    safe_share_title = json.dumps(
        f"{document_title} - {reference}"
    ).replace("</", "<\\/")

    safe_share_text = json.dumps(
        whatsapp_payment_message,
        ensure_ascii=False
    ).replace("</", "<\\/")

    components.html(
        f"""
        <div style="font-family:Arial,sans-serif;">
          <button id="pp-share-pdf" type="button" style="width:100%;
            background:#0f766e;color:#fff;border:0;border-radius:8px;
            padding:11px 14px;font-size:14px;font-weight:600;cursor:pointer;">
            📲 Share Invoice PDF
          </button>
          <div id="pp-share-status" style="font-size:11px;color:#64748b;margin-top:6px;"></div>
        </div>
        <script>
          const pdfBase64 = "{pdf_b64}";
          const shareButton = document.getElementById("pp-share-pdf");
          const shareStatus = document.getElementById("pp-share-status");

          shareButton.addEventListener("click", async function () {{
            try {{
              if (!navigator.share || !navigator.canShare) {{
                shareStatus.textContent = "This browser cannot share files directly. Download the PDF, then attach it in WhatsApp.";
                return;
              }}

              const binary = atob(pdfBase64);
              const bytes = new Uint8Array(binary.length);

              for (let i = 0; i < binary.length; i++) {{
                bytes[i] = binary.charCodeAt(i);
              }}

              const file = new File(
                [bytes],
                {safe_share_name},
                {{ type: "application/pdf" }}
              );

              const shareData = {{
                files: [file],
                title: {safe_share_title},
                text: {safe_share_text}
              }};

              if (!navigator.canShare({{ files: [file] }})) {{
                shareStatus.textContent = "File sharing is not supported here. Download the PDF and attach it in WhatsApp.";
                return;
              }}

              await navigator.share(shareData);
              shareStatus.textContent = "Share sheet opened. Choose WhatsApp to send the PDF.";

            }} catch (error) {{
              if (error && error.name === "AbortError") {{
                shareStatus.textContent = "Sharing cancelled.";
              }} else {{
                shareStatus.textContent = "Could not share from this browser. Download the PDF and attach it in WhatsApp.";
              }}
            }}
          }});
        </script>
        """,
        height=78,
        scrolling=False,
    )
with download_col:
    st.download_button(
        "⬇️ Download Invoice PDF",
        data=invoice_pdf,
        file_name=f"ParchiPay-{reference}.pdf",
        mime="application/pdf",
        use_container_width=True,
        disabled=not receipt_valid,
    )

st.link_button(
    "Open WhatsApp Message",
    wa_url,
    use_container_width=True,
    disabled=not receipt_valid,
)
st.caption("If direct file sharing is unavailable, download the PDF, open WhatsApp, and attach the downloaded PDF manually. The WhatsApp message link alone sends text, not an attachment.")

st.divider()
save_col1, save_col2 = st.columns(2)
with save_col1:
    save_clicked = st.button(
        "💾 Save to Cloud History",
        use_container_width=True,
        disabled=not receipt_valid,
    )
with save_col2:
    st.caption("Cloud saving requires login and a matching business profile.")


# =========================================================
# SAVE TO EXISTING SUPABASE TABLE — LOGIN REQUIRED
# =========================================================

if save_clicked:
    if not is_authenticated:
        st.session_state["show_authentication_screen"] = True
        st.rerun()
    else:
        try:
            supabase.table("parchipay_records").insert({
                "user_id": st.session_state["auth_user_id"],
                "receipt_type": "shop" if is_shop else "coaching",
                "business_name": business_display,
                "upi_id": upi.strip() or None,
                "person_name": person_display or None,
                "person_phone": digits or None,
                "batch_or_period": batch_period_display or None,
                "amount_paid": float(paid_record),
                "amount_due": float(due_record),
                "receipt_text": bill_text,
            }).execute()

            st.success(f"Document {reference} saved successfully.")
            st.info(
                "The saved reference is an internal ParchiPay reference. "
                "For registered GST documents, use and maintain the statutory "
                "serial number entered above."
            )

            st.session_state[f"receipt_reference_{mode_key}"] = (
                str(uuid.uuid4()).split("-")[0].upper()
            )

        except Exception:
            st.error(
                "Could not save the document. Please try again later."
            )


# =========================================================
# SAVED HISTORY — LOGIN REQUIRED
# =========================================================

with st.expander("📜 View Saved History & Pending Dues"):

    if not is_authenticated:
        st.info(
            "Cloud History is available after login. "
            "You can still create and share bills as a guest."
        )

        if st.button(
            "Login to View History",
            key="guest_history_login",
        ):
            st.session_state["show_authentication_screen"] = True
            st.rerun()

    else:
        default_search = (
            business_display
            if business_display not in ["My Store", "Coaching Institute"]
            else ""
        )

        search_business = st.text_input(
            "Enter your exact Shop or Coaching Name",
            value=default_search,
        )

        if search_business.strip():
            try:
                response = (
                    supabase.table("parchipay_records")
                    .select(
                        "created_at, receipt_type, person_name, "
                        "batch_or_period, amount_paid, amount_due"
                    )
                    .eq("user_id", st.session_state["auth_user_id"])
                    .eq("business_name", search_business.strip())
                    .order("created_at", desc=True)
                    .limit(20)
                    .execute()
                )

                if response.data:
                    st.dataframe(
                        response.data,
                        use_container_width=True,
                    )
                else:
                    st.caption(
                        "No records found for this business name."
                    )

            except Exception:
                st.error(
                    "Could not load history. Please try again later."
                )

