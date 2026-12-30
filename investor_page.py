"""Investor pages: Home and My Preferences."""
import pandas as pd
import streamlit as st

import analysis_page
import config as cfg
import database as db
import financial_model as fm
import matching_engine as me
import theme
import ui
from home_page import greeting


def rank(claims, profile):
    """Claims with their match score for this investor, best first; the scores are saved."""
    out = []
    for c in claims:
        score, parts = me.calculate_match_score(c, profile, fm.assess_claim(c)["expected_net_recovery"])
        out.append((score, c, parts))
    out.sort(key=lambda x: -x[0])
    return out


def home(user, claims):
    hello, icon = greeting()
    theme.banner(f"{hello}, {user['full_name'].split()[0]} {icon}",
                 f"Claims checked and approved by {cfg.FIRM_NAME}")
    profile = db.get_investor_profile(user["username"])
    interests = {i["claim_id"]: i for i in db.get_interests(user["username"])}
    mine = [c for c in claims if c["status"] != cfg.ST_APPROVED]
    open_ = [c for c in claims if c["status"] == cfg.ST_APPROVED]
    for col, card in zip(st.columns(4, gap="small"), [
            ("📑", "Open claims", len(open_), "Approved by the law firm"),
            ("💼", "Funding needed", ui.money(sum(c["funding_required"] for c in open_)), "Across open claims"),
            ("🤝", "My requests", len(interests),
             f"{sum(i['status'] == 'Access granted' for i in interests.values())} with full access"),
            ("🏦", "Claims I fund", len(mine), ui.money(sum(interests[c["claim_id"]]["amount"] for c in mine
                                                          if c["claim_id"] in interests)))]):
        with col:
            theme.kpi_card(*card)
    if not profile:
        theme.alert_item("blue", "Set your preferences", "Then the claims are ranked by how well they fit you.")
        if st.button("Set my preferences"):
            ui.goto("🎯 My Preferences")

    if mine:
        with st.container(border=True):
            theme.panel_header("Claims I fund")
            for c in mine:
                _row(c, None, None)
    if not open_:
        st.info("No approved claims are open right now. Please check again later.")
        return
    ranked = rank(open_, profile) if profile else [(None, c, None) for c in
                                                   sorted(open_, key=lambda c: -(c["lfrs_score"] or 0))]
    if profile:
        db.save_matches([(c["claim_id"], profile["funder_id"], s, p) for s, c, p in ranked])
    with st.container(border=True):
        theme.panel_header("Open claims", "best match first" if profile else "highest LFRS first")
        for score, c, _ in ranked:
            _row(c, score, interests.get(c["claim_id"]))


def _row(c, score, interest):
    _, s = analysis_page.simulate(c)
    a, b, d, e = st.columns([2.2, 2.6, 1.4, 1.1], gap="small")
    with a:
        ui.html_block(f"<b>{c['claim_id']}</b> · {c['claim_type']}<br>"
                      + ui.badge(interest["status"] if interest and c["status"] == cfg.ST_APPROVED else c["status"]))
    with b:
        st.write(f"LFRS **{c['lfrs_score']:.1f}** · needs **{ui.money(c['funding_required'])}** of "
                 f"{ui.money(c['claim_value'])}")
        st.caption(f"{c['estimated_duration']} months · expected ROI {s['mean_roi'] * 100:.0f}% · "
                   f"chance of loss {s['prob_loss'] * 100:.0f}%")
    with d:
        if score is not None:
            st.progress(int(score), text=f"Match {score:.0f}%")
    with e:
        if st.button("Analyse", key=f"open_{c['claim_id']}", use_container_width=True):
            ui.goto("🔍 Claim Analysis", c["claim_id"])


def preferences(user):
    theme.banner("My Preferences", "Tell us what you look for, and the claims are ranked for you")
    p = db.get_investor_profile(user["username"]) or {}
    types = ["Any", *cfg.CLAIM_TYPES]
    risks = ["Low", "Moderate", "High"]
    with st.form("prefs"):
        a, b = st.columns(2, gap="medium")
        with a:
            name = st.text_input("Investor or company name", value=p.get("funder_name", user["full_name"]))
            budget = st.number_input("Most I would invest in one claim (PKR)", min_value=0, step=1_000_000,
                                     value=int(p.get("max_investment", 10_000_000)))
            kind = st.selectbox("Claim type I prefer", types,
                                index=types.index(p["preferred_claim_type"]) if p.get("preferred_claim_type") in types else 0)
        with b:
            appetite = st.select_slider("Risk I accept", risks, value=p.get("risk_appetite", "Moderate"))
            horizon = st.slider("Longest time I can wait (months)", 6, 120, int(p.get("investment_horizon_months", 36)))
        if st.form_submit_button("Save my preferences"):
            if not name.strip() or budget <= 0:
                st.error("Enter a name and an amount above zero.")
            else:
                db.save_investor_profile(user["username"], name.strip(), budget, appetite, kind, horizon)
                db.audit(user, "Investor preferences saved")
                ui.flash("Your preferences were saved.")
                st.rerun()
    with st.container(border=True):
        theme.panel_title("How the match score works")
        st.dataframe(pd.DataFrame([{"Part": me.LABELS[k], "Weight": f"{w * 100:.0f}%"} for k, w in me.WEIGHTS.items()]),
                     hide_index=True, use_container_width=True)
