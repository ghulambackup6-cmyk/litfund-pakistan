"""Investment Seeker pages: Home and My Claims."""
import pandas as pd
import streamlit as st

import analysis_page
import config as cfg
import database as db
import financial_model as fm
import submit_page
import theme
import ui
from home_page import greeting

SUBMIT, KYC, ANALYSIS, CLAIMS = "📋 Submit Claim", "🪪 KYC Verification", "🔍 Claim Analysis", "📁 My Claims"


def home(user, claims):
    hello, icon = greeting()
    theme.banner(f"{hello}, {user['full_name'].split()[0]} {icon}",
                 "Submit your claim, get it assessed, and find an investor")
    kyc = db.get_kyc(user["username"])
    status = kyc["status"] if kyc else cfg.KYC_NONE
    ids = {c["claim_id"] for c in claims}
    interested = sum(i["claim_id"] in ids for i in db.get_interests())
    for col, (card, neg) in zip(st.columns(4, gap="small"), [
            (("📑", "My claims", len(claims), f"{sum(c['status'] == cfg.ST_REVIEW for c in claims)} under review"), False),
            (("💼", "Funding I need", ui.money(sum(c["funding_required"] for c in claims)),
              f"Claims worth {ui.money(sum(c['claim_value'] for c in claims))}"), False),
            (("🪪", "KYC", status, "Needed before investors see a claim" if status != cfg.KYC_VERIFIED else
              "You are verified"), status != cfg.KYC_VERIFIED),
            (("🤝", "Interested investors", interested, "Handled by " + cfg.FIRM_NAME), False)]):
        with col:
            theme.kpi_card(*card, negative=neg)

    left, right = st.columns([1.7, 1], gap="medium")
    with right:
        with st.container(border=True):
            theme.panel_header("What to do next")
            todo = False
            if status in (cfg.KYC_NONE, cfg.KYC_REJECTED):
                todo = True
                theme.alert_item("red" if status == cfg.KYC_REJECTED else "blue", "Complete your KYC",
                                 (kyc or {}).get("review_note") or "It is needed before investors can see your claim.")
                if st.button("Open KYC", use_container_width=True):
                    ui.goto(KYC)
            for c in claims:
                if c["status"] == cfg.ST_CHANGES:
                    todo = True
                    theme.alert_item("amber", f"{c['claim_id']}: changes requested", c["status_note"] or "")
                    if st.button(f"Change {c['claim_id']}", use_container_width=True, key=f"fix_{c['claim_id']}"):
                        submit_page.start_edit(c)
                        ui.goto(SUBMIT)
            if not claims:
                todo = True
                theme.alert_item("blue", "Submit your first claim", "Upload the case PDF and the AI fills the form.")
            if not todo:
                theme.alert_item("green", "Nothing to do", f"{cfg.FIRM_NAME} will contact you when something is needed.")
            if st.button("Submit a claim", use_container_width=True):
                ui.goto(SUBMIT)
    with left:
        if not claims:
            ui.firm_box("How it works", "1. Submit a claim with its PDF.  2. Complete your KYC.  "
                        f"3. {cfg.FIRM_NAME} assesses the claim.  4. Approved claims are shown to investors.")
        for c in claims[:5]:
            with st.container(border=True):
                theme.panel_header(f"{c['claim_id']} · {c['claimant_name']} vs {c['defendant_name']}", c["status"])
                a, b, d = st.columns(3)
                a.metric("LFRS", f"{c['lfrs_score']:.1f}")
                b.metric("Claim amount", ui.money(c["claim_value"]))
                d.metric("Expected recovery", ui.money(fm.assess_claim(c)["expected_recovery"]))
                ui.timeline(c["status"])
                if st.button("Open analysis", key=f"an_{c['claim_id']}"):
                    ui.goto(ANALYSIS, c["claim_id"])
        if len(claims) > 5 and st.button("See all my claims"):
            ui.goto(CLAIMS)


def my_claims(user, claims):
    theme.banner("My Claims", "Status, scores and changes")
    if not claims:
        st.info("You have no claims yet.")
        if st.button("Submit a claim"):
            ui.goto(SUBMIT)
        return
    with st.container(border=True):
        theme.panel_title("All my claims")
        st.dataframe(pd.DataFrame([{
            "Claim": c["claim_id"], "Defendant": c["defendant_name"], "Type": c["claim_type"],
            "Amount": ui.money(c["claim_value"]), "Funding": ui.money(c["funding_required"]),
            "LFRS": c["lfrs_score"], "Rated by": cfg.FIRM_NAME if c["score_basis"] == "firm" else "My own values",
            "Status": c["status"], "Submitted": ui.day(c["created_at"])} for c in claims]),
            hide_index=True, use_container_width=True)
    claim = ui.pick_claim(claims, "mine")
    if claim["status_note"]:
        theme.alert_item("red" if claim["status"] == cfg.ST_REJECTED else "amber",
                         f"Message from {cfg.FIRM_NAME}", claim["status_note"])
    analysis_page.progress_section(claim)
    a, b, _ = st.columns([1, 1, 2])
    if a.button("Open analysis", use_container_width=True):
        ui.goto(ANALYSIS, claim["claim_id"])
    if claim["status"] in cfg.EDITABLE_BY_SEEKER:
        if b.button("Change this claim", use_container_width=True):
            submit_page.start_edit(claim)
            ui.goto(SUBMIT)
        st.caption(f"If you change a claim, {cfg.FIRM_NAME} assesses it again.")
