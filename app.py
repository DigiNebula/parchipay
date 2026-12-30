import streamlit as st

NEW_PARCHIPAY_URL = "https://parchipay-web.anshpandey99330.workers.dev/"

st.set_page_config(
    page_title="ParchiPay has moved — DigiNebula",
    page_icon="🚀",
    layout="centered",
)

st.markdown("""
<style>
.stApp {
    background-color: #f8fafc;
}
.main .block-container {
    max-width: 700px;
    padding-top: 5rem;
    text-align: center;
}
h1 {
    color: #172554;
}
</style>
""", unsafe_allow_html=True)

st.title("ParchiPay has moved! 🚀")

st.markdown("""
ParchiPay is now running on its **new web platform**.

We've moved from Streamlit to a new React-powered experience,
hosted on Cloudflare.
""")

st.link_button(
    "Open the new ParchiPay website",
    NEW_PARCHIPAY_URL,
    type="primary",
    use_container_width=True,
)

st.divider()

st.caption("Thank you for using ParchiPay.")
st.markdown("**— Team DigiNebula**")
