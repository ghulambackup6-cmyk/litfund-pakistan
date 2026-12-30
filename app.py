"""LitFund Pakistan: entry point. Sign-in, sidebar for the user's role, and page routing.

Run with:  streamlit run app.py
"""
import streamlit as st

import access
import admin_page
import ahp_page
import analysis_page
import auth
import casefile_page
import config as cfg
import database as db
import firm_page
import investor_page
import kyc_page
import market_page
import portfolio_page
import redacted_page
import regulatory_page
import risk_engine as risk
import seeker_page
import submit_page
import theme
import tools_page
import ui
import validation_page
import workflow

st.set_page_config(page_title="LitFund Pakistan", layout="wide", page_icon="⚖️", initial_sidebar_state="expanded")
theme.inject_css()
db.initialize_database()
workflow.load_weights()


# -------------------- SIGN-IN --------------------
def _setup_tab():
    """Only on the very first start: create the single law firm account."""
    auth.setup_code()
    st.caption(f"First start: create the one administrator account of {cfg.FIRM_NAME}. "
               "The setup code is shown in the terminal window that runs the app.")
    with st.form("setup_form"):
        code = st.text_input("Setup code")
        username = st.text_input("Username", value="mablaw")
        pw1 = st.text_input("Password (8 or more characters, with a letter and a number)", type="password")
        pw2 = st.text_input("Password again", type="password")
        if st.form_submit_button("Create law firm account"):
            if pw1 != pw2:
                st.error("The passwords are not the same.")
            else:
                ok, message = auth.create_firm_account(username, pw1, code)
                if ok:
                    ui.flash(message)
                    st.rerun()
                st.error(message)


def _login_tab():
    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Login"):
            user, problem = auth.login_user(username, password)
            if user:
                st.session_state.clear()            # nothing of an earlier user stays in the session
                st.session_state["user"] = user
                st.rerun()
            st.error(problem)


def _signup_tab():
    with st.form("signup_form"):
        username = st.text_input("Choose a Username")
        password = st.text_input("Choose a Password (8 or more characters, with a letter and a number)", type="password")
        full_name = st.text_input("Full Name")
        role = st.selectbox("Role", cfg.SIGNUP_ROLES)
        gender = st.selectbox("Gender", ["Male", "Female"])
        if st.form_submit_button("Create Account"):
            ok, message = auth.register_user(username, password, full_name, role)
            if ok:
                theme.save_gender(full_name, gender)
            (st.success if ok else st.error)(message)


def sign_in():
    theme.login_css()
    left, right = st.columns([1.25, 1], gap="small")
    with left:
        theme.login_left()
    with right:
        theme.login_intro()
        st.write("")
        ui.show_flash()
        pages = [("Login", _login_tab), ("Sign Up", _signup_tab)]
        if db.get_firm_user() is None:
            pages.insert(0, ("Law Firm Setup", _setup_tab))
        for tab, (_, page) in zip(st.tabs([name for name, _ in pages]), pages):
            with tab:
                page()
        theme.login_roles()


user = auth.current_user(st.session_state.get("user"))
if user is None:
    st.session_state.pop("user", None)
    sign_in()
    st.stop()

# -------------------- DATA THIS USER MAY SEE --------------------
claims = access.visible_claims(user)
funders = db.get_all_funders() if access.is_firm(user) else []

ACCOUNT = ("👤 My Account", lambda: admin_page.account(user))
PAGES = {
    cfg.ROLE_SEEKER: [
        ("🏠 Home", lambda: seeker_page.home(user, claims)),
        ("📋 Submit Claim", lambda: submit_page.render(user)),
        ("📁 My Claims", lambda: seeker_page.my_claims(user, claims)),
        ("🔍 Claim Analysis", lambda: analysis_page.render(user, claims)),
        ("🪪 KYC Verification", lambda: kyc_page.render(user)),
        ("🗂️ Case File", lambda: casefile_page.render(user, claims)),
        ACCOUNT,
    ],
    cfg.ROLE_INVESTOR: [
        ("🏠 Home", lambda: investor_page.home(user, claims)),
        ("🔍 Claim Analysis", lambda: analysis_page.render(user, claims)),
        ("💹 Capital Market", lambda: market_page.render(user, claims)),
        ("🎯 My Preferences", lambda: investor_page.preferences(user)),
        ACCOUNT,
    ],
    cfg.ROLE_FIRM: [
        ("🏠 Home", lambda: firm_page.home(user, claims, funders)),
        (firm_page.REVIEWS, lambda: firm_page.reviews(user, claims)),
        (firm_page.KYC, lambda: kyc_page.render_review(user)),
        (firm_page.INVESTORS, lambda: firm_page.investors(user, claims, funders)),
        ("🔍 Claim Analysis", lambda: analysis_page.render(user, claims)),
        ("🗂️ Case File", lambda: casefile_page.render(user, claims)),
        ("💹 Capital Market", lambda: market_page.render(user, claims)),
        ("📈 Portfolio Analytics", lambda: portfolio_page.render(claims)),
        ("📊 Risk Assessment (LFRS)", lambda: tools_page.risk_page(claims)),
        ("💰 Funding Assessment", lambda: tools_page.funding_page(claims)),
        ("🎲 Monte Carlo Simulation", lambda: tools_page.monte_carlo_page(claims)),
        ("🎚️ Sensitivity Analysis", lambda: tools_page.sensitivity_page(claims)),
        ("🧪 Case Simulation", tools_page.simulation_page),
        ("🧮 AHP Weights", lambda: ahp_page.render(user, dict(risk.WEIGHTS))),
        ("✅ Validation", lambda: validation_page.render(claims)),
        ("🛡️ Regulatory Checklist", lambda: regulatory_page.render(user, claims)),
        ("🕶️ Redacted Summary", lambda: redacted_page.render(claims)),
        ("🔐 Admin Dashboard", lambda: admin_page.render(user, claims, funders)),
        ACCOUNT,
    ],
}[user["role"]]
routes = dict(PAGES)

# -------------------- SIDEBAR --------------------
theme.sidebar_brand()
theme.sidebar_user(user["full_name"], user["role"])
if st.sidebar.button("Logout"):
    db.audit(user, "Signed out")
    st.session_state.clear()
    st.rerun()

target = st.session_state.pop("_goto", None)
if target in routes:
    st.session_state["nav"] = target
page = st.sidebar.radio("Navigate", list(routes), key="nav")
st.sidebar.caption(f"⚖️ Law firm partner: {cfg.FIRM_NAME}")

# Keep a half-filled claim form while the user visits other pages.
for key in [k for k in st.session_state if str(k).startswith("sc_")]:
    st.session_state[key] = st.session_state[key]

# -------------------- PAGE --------------------
theme.topbar(user["full_name"], user["role"], claims, funders)
ui.show_flash()
try:
    routes[page]()
except workflow.NotAllowed as problem:
    st.error(str(problem))
