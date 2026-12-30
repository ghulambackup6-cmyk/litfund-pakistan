"""Law firm administration: claims register, users, audit trail and demo data. Also My Account for every role."""
import pandas as pd
import streamlit as st

import auth
import config as cfg
import database as db
import demo_data
import theme
import ui


def account(user):
    theme.banner("My Account", "Your profile and password")
    with st.container(border=True):
        theme.panel_title("Profile")
        ui.facts([("Name", user["full_name"]), ("Username", user["username"]), ("Role", user["role"])])
    with st.form("password", clear_on_submit=True):
        theme.panel_title("Change password")
        old = st.text_input("Current password", type="password")
        new = st.text_input("New password (8 or more characters, with a letter and a number)", type="password")
        again = st.text_input("New password again", type="password")
        if st.form_submit_button("Change password"):
            ok, message = (False, "The new passwords are not the same.") if new != again else \
                auth.change_password(user["username"], old, new)
            (st.success if ok else st.error)(message)


def _register(claims):
    if not claims:
        st.info("No claims yet.")
        return
    df = pd.DataFrame(claims).drop(columns=["amount_parts", "is_demo"])
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.download_button("Download claims (CSV)", df.to_csv(index=False).encode("utf-8"),
                       file_name="litfund_claims.csv", mime="text/csv")


def _users(user):
    users = db.get_users()
    st.dataframe(pd.DataFrame([{
        "Username": u["username"], "Name": u["full_name"], "Role": u["role"],
        "Active": "Yes" if u["active"] else "No", "Demo": "Yes" if u["is_demo"] else "", "Joined": ui.day(u["created_at"])}
        for u in users]), hide_index=True, use_container_width=True)
    others = {u["username"]: u for u in users if u["role"] != cfg.ROLE_FIRM}
    if others:
        a, b = st.columns([2, 1], vertical_alignment="bottom")
        who = a.selectbox("Account", list(others))
        active = others[who]["active"]
        if b.button("Disable account" if active else "Enable account", use_container_width=True):
            db.update_user(who, active=0 if active else 1)
            db.audit(user, "Account disabled" if active else "Account enabled", detail=who)
            ui.flash(f"{who} was {'disabled' if active else 'enabled'}.")
            st.rerun()
    st.caption(f"There is one law firm account only. It belongs to {cfg.FIRM_NAME}.")


def _audit():
    rows = db.get_audit()
    if not rows:
        return
    df = pd.DataFrame(rows).drop(columns=["id"])
    df.columns = ["Time", "User", "Role", "Action", "Claim", "Detail"]
    q = st.text_input("Filter", placeholder="user, action or claim ID")
    if q:
        df = df[df.astype(str).apply(lambda r: q.lower() in " ".join(r).lower(), axis=1)]
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.download_button("Download audit trail (CSV)", df.to_csv(index=False).encode("utf-8"),
                       file_name="audit_trail.csv", mime="text/csv")
    st.caption("The latest 1,000 entries. Entries cannot be changed or deleted.")


def _demo(user):
    loaded = [u["username"] for u in db.get_users() if u["is_demo"]]
    st.write("Demo data adds sample accounts and sample claims in every stage, for a presentation. "
             "Your own accounts and claims are not touched.")
    st.write("Accounts: **" + "**, **".join(demo_data.ACCOUNTS) + "**")
    if loaded:
        theme.alert_item("green", "Demo data is loaded", "Loading it again puts everything back to the start.")
    with st.form("demo"):
        pw = st.text_input("Password for the demo accounts (you choose it)", type="password")
        if st.form_submit_button("Reset demo data" if loaded else "Load demo data"):
            problem = auth.password_problem(pw)
            if problem:
                st.error(problem)
            else:
                with st.spinner("Preparing sample claims…"):
                    demo_data.load(pw)
                db.audit(user, "Demo data loaded")
                ui.flash("Demo data is ready. Sign in with a demo account in another browser window.")
                st.rerun()
    if loaded and st.button("Remove demo data"):
        db.clear_demo()
        db.audit(user, "Demo data removed")
        ui.flash("Demo data was removed.")
        st.rerun()


def render(user, claims, funders):
    theme.banner("Admin Dashboard", f"Platform-wide oversight for {cfg.FIRM_NAME}")
    users = db.get_users()
    for col, item in zip(st.columns(4), [
            ("📑", len(claims), "Claims"), ("👥", sum(u["role"] == cfg.ROLE_SEEKER for u in users), "Investment Seekers"),
            ("🏦", sum(u["role"] == cfg.ROLE_INVESTOR for u in users), "Investors"),
            ("📈", f"{sum(c['lfrs_score'] or 0 for c in claims) / len(claims):.1f}" if claims else "-", "Average LFRS")]):
        with col:
            theme.pill(*item)
    tabs = st.tabs(["All Claims", "Users", "Audit Trail", "Demo Data"])
    with tabs[0]:
        _register(claims)
    with tabs[1]:
        _users(user)
    with tabs[2]:
        _audit()
    with tabs[3]:
        _demo(user)
