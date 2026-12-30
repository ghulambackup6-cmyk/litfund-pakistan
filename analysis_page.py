"""Claim Analysis: everything about one claim on a single page.

The same page serves all three roles. What it shows depends on access.py: an investor sees KYC status,
ratings and figures, but no names, documents or private notes until the law firm grants full access.
"""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import access
import config as cfg
import database as db
import document_analyzer as da
import financial_model as fm
import matching_engine as me
import monte_carlo as mc
import report_generator as rg
import risk_engine as risk
import theme
import ui
import workflow


@st.cache_data(show_spinner=False)
def _simulate(value, funding, p, duration, solvency, share):
    sim = mc.run_simulation(value, funding, p, duration, solvency, share)
    return sim["net"], sim["summary"]


def simulate(claim, share=cfg.DEFAULT_FUNDER_SHARE):
    return _simulate(claim["claim_value"], claim["funding_required"], claim["probability_of_recovery"] / 100,
                     claim["estimated_duration"], claim["defendant_solvency"], share / 100)


def _header(user, claim, money, summary):
    cols = st.columns(5, gap="small")
    items = [("🎯", f"{claim['lfrs_score']:.1f}", claim["lfrs_classification"]),
             ("💼", ui.money(claim["claim_value"]), "Claim amount"),
             ("🏦", ui.money(claim["funding_required"]), "Funding required"),
             ("💵", ui.money(money["expected_recovery"]), "Expected recovery"),
             ("📉", f"{summary['prob_loss'] * 100:.0f}%", "Investor's chance of loss")]
    for col, item in zip(cols, items):
        with col:
            theme.pill(*item)


def _overview(user, claim, money):
    left, right = st.columns([1.6, 1], gap="medium")
    with left:
        with st.container(border=True):
            theme.panel_header(f"Claim {claim['claim_id']}",
                               "full access" if not claim.get("redacted") else "names hidden")
            ui.facts([("Claimant", claim["claimant_name"]), ("Defendant", claim["defendant_name"]),
                      ("Claim type", claim["claim_type"]), ("Nature", claim["dispute_nature"]),
                      ("Jurisdiction", ", ".join(x for x in (claim["city"], claim["province"], claim["country"]) if x)),
                      ("Case stage", claim["case_stage"]),
                      ("Estimated duration", f"{claim['estimated_duration']} months"),
                      ("Submitted", ui.day(claim["created_at"])), ("Funding suitability", money["suitability"])])
            if claim["summary"]:
                st.write("")
                st.write(claim["summary"])
    with right:
        with st.container(border=True):
            k = access.kyc_public_view(claim)
            theme.panel_header("KYC of the claimant", k["status"])
            if k["status"] == cfg.KYC_VERIFIED:
                theme.alert_item("green", "✅ Identity verified",
                                 f"{k['party_type']}, checked by {cfg.FIRM_NAME} on {ui.day(k['reviewed_at'])}")
            elif k["status"] == cfg.KYC_NONE:
                theme.alert_item("blue", "KYC not submitted yet")
            else:
                theme.alert_item("amber" if k["status"] == cfg.KYC_PENDING else "red", f"KYC {k['status'].lower()}")
            if access.is_investor(user):
                st.caption("ID numbers and documents are never shown to investors.")
            if access.is_seeker(user) and k["status"] in (cfg.KYC_NONE, cfg.KYC_REJECTED):
                if st.button("Go to KYC"):
                    ui.goto("🪪 KYC Verification")


def _score(claim):
    result = risk.score_claim(claim)
    a, b = st.columns([1, 1.7], gap="medium")
    with a:
        with st.container(border=True):
            theme.panel_header("LFRS risk score", "MAB Law rating" if claim["score_basis"] == "firm"
                               else "preliminary")
            st.plotly_chart(ui.gauge(claim["lfrs_score"], 235), use_container_width=True, key="an_gauge")
            st.write(f"**{claim['lfrs_classification']}**")
            st.caption(f"Based on the ratings of {cfg.FIRM_NAME}." if claim["score_basis"] == "firm"
                       else f"Based on the claimant's own values. {cfg.FIRM_NAME} has not rated this claim yet.")
    with b:
        with st.container(border=True):
            theme.panel_header("What drives the score", "points added out of the maximum")
            keys = list(risk.WEIGHTS)[::-1]
            got = [result["factor_scores"][k] * risk.WEIGHTS[k] * 10 for k in keys]
            lost = [risk.WEIGHTS[k] * 100 - g for k, g in zip(keys, got)]
            names = [risk.FACTOR_LABELS[k] for k in keys]
            fig = go.Figure([
                go.Bar(y=names, x=got, orientation="h", marker_color=theme.CYAN, name="Points earned",
                       text=[f"{result['factor_scores'][k]}/10" for k in keys], textposition="inside"),
                go.Bar(y=names, x=lost, orientation="h", marker_color=theme.BORDER, name="Points missed")])
            fig.update_layout(barmode="stack", height=300, margin=dict(l=8, r=8, t=6, b=8),
                              legend=dict(orientation="h", y=1.12, x=0), xaxis_title="LFRS points")
            st.plotly_chart(fig, use_container_width=True, key="an_factors")
    e1, e2 = st.columns(2, gap="medium")
    with e1:
        with st.container(border=True):
            theme.panel_title("✅ What helps this claim")
            for f in result["explanation"]["positive_factors"] or ["No factor scores 7 or more."]:
                st.write(f"- {f}")
    with e2:
        with st.container(border=True):
            theme.panel_title("⚠️ What weakens this claim")
            for f in result["explanation"]["negative_factors"] or ["No factor scores 4 or less."]:
                st.write(f"- {f}")


def ratings_section(user, claim):
    """AI and claimant values next to the law firm's values, with the match percentage."""
    ratings = db.get_ratings(claim["claim_id"])
    firm, ai, seeker = ratings.get("firm"), ratings.get("ai"), ratings.get("seeker")
    if firm is None:
        ui.firm_box("Expert Legal Assessment: pending",
                    "The law firm has not rated this claim yet. The match percentage appears after its assessment.",
                    "Pending")
        if ai:
            with st.container(border=True):
                theme.panel_header("AI-generated assessment", "waiting for the law firm")
                ui.facts([(da.FIELD_LABELS[k], v) for k, v in ai["factors"].items()])
            ui.ai_notice()
        return

    demo = "Demo rating" if firm["is_demo"] else "Completed"
    note = firm["public_note"] or "The law firm has completed its assessment."
    ui.firm_box("Expert Legal Assessment", note, demo)
    if firm["is_demo"]:
        st.caption(f"This is sample data for the demonstration. It is not a real opinion of {cfg.FIRM_NAME}.")
    if access.is_firm(user) and firm["private_note"]:
        theme.report_item("Private note (law firm only)", firm["private_note"])

    sources = [(n, r) for n, r in (("AI analysis", ai), ("Claimant's values", seeker)) if r]
    if not sources:
        return
    cols = st.columns(len(sources) + 1, gap="medium")
    for col, (name, r) in zip(cols, sources):
        rows, match = da.compare_ratings(r["factors"], firm["factors"])
        merits = next((x["match"] for x in rows if x["field"] == "legal_merits"), None)
        with col:
            theme.pill("🤝", f"{match:.0f}%", f"{name}: match with {cfg.FIRM_NAME}"
                       + (f" (legal merits {merits:.0f}%)" if merits is not None else ""))
    with cols[-1]:
        gap = firm["lfrs_score"] - seeker["lfrs_score"] if seeker and seeker["lfrs_score"] is not None else 0
        theme.pill("⚖️", f"{firm['lfrs_score']:.1f}", f"LFRS by the law firm ({gap:+.1f} vs claimant)")
    with st.container(border=True):
        theme.panel_header("Factor by factor")
        for tab, (name, r) in zip(st.tabs([n for n, _ in sources]), sources):
            with tab:
                ui.comparison(da.compare_ratings(r["factors"], firm["factors"])[0], name)
        st.caption("Match = 100 − difference ÷ the largest possible difference × 100. The overall match is the average "
                   "of the factors that both sides rated.")
    if ai:
        ui.ai_notice()


def _recovery(claim, share):
    money = fm.assess_claim(claim, share / 100)
    a, b = st.columns([1.25, 1], gap="medium")
    rows = money["scenarios"]
    with a:
        with st.container(border=True):
            theme.panel_header("Recovery scenarios", f"investor's share {share}% after capital is repaid")
            fig = go.Figure()
            for label, key, color in (("Investor receives", "funder_receives", theme.CYAN),
                                      ("Claimant receives", "claimant_receives", theme.BLUE)):
                vals = [r[key] / 1e6 for r in rows.values()]
                fig.add_trace(go.Bar(x=list(rows), y=vals, name=label, marker_color=color,
                                     text=[f"{v:,.1f}M" for v in vals]))
            fig.update_layout(barmode="stack", height=280, yaxis_title="PKR M", margin=dict(l=8, r=8, t=6, b=8),
                              legend=dict(orientation="h", y=1.12, x=0))
            st.plotly_chart(fig, use_container_width=True, key="an_scen")
    with b:
        with st.container(border=True):
            theme.panel_header("Scenario details")
            st.dataframe(pd.DataFrame([{
                "Scenario": n, "Recovery chance": f"{r['probability_of_recovery']:.0f}%",
                "Duration": f"{r['duration_months']} months", "Expected recovery": ui.money(r["expected_recovery"]),
                "After costs": ui.money(r["expected_net_recovery"])} for n, r in rows.items()]),
                hide_index=True, use_container_width=True)
            theme.report_item("Funding suitability", money["suitability"])


def _simulation(claim, share):
    net, s = simulate(claim, share)
    with st.container(border=True):
        theme.panel_header("Investor's risk (Monte Carlo)", "10,000 simulated outcomes")
        a, b = st.columns([1, 1.6], gap="medium")
        with a:
            c1, c2 = st.columns(2, gap="small")
            with c1:
                theme.pill("💵", f"{s['mean_net'] / 1e6:,.1f}M", "Expected net result (PKR)")
                theme.pill("🛑", f"{s['var95'] / 1e6:,.1f}M", "VaR 95% (PKR)")
            with c2:
                theme.pill("📉", f"{s['prob_loss'] * 100:.0f}%", "Probability of loss")
                theme.pill("📈", f"{s['mean_roi'] * 100:.0f}%", "Expected ROI")
            st.caption("The result assumes the claim's own recovery chance. It is not calibrated on real cases.")
        with b:
            fig = px.histogram(x=net / 1e6, nbins=50)
            fig.update_traces(marker_color=theme.BLUE)
            fig.add_vline(x=0, line_dash="dash", line_color=theme.MUTED, annotation_text="Break-even")
            fig.add_vline(x=s["mean_net"] / 1e6, line_color=theme.CYAN, annotation_text="Mean")
            fig.update_layout(height=250, showlegend=False, xaxis_title="Investor's net result (PKR M)",
                              yaxis_title="Runs", margin=dict(l=8, r=8, t=16, b=8))
            st.plotly_chart(fig, use_container_width=True, key="an_mc")


def progress_section(claim):
    with st.container(border=True):
        theme.panel_header("Case progress", claim["status"])
        ui.timeline(claim["status"])
        done = db.get_milestones(claim["claim_id"])
        if done:
            pct = sum(p for i, (_, p) in enumerate(cfg.MILESTONES) if i in done)
            st.progress(pct / 100, text=f"{len(done)} of {len(cfg.MILESTONES)} milestones, {pct}% of funding released")


def documents_section(user, claim, key):
    docs = access.visible_documents(user, claim)
    for d in docs:
        full = access.open_document(user, d["doc_id"])
        st.download_button(f"📎 {d['title']} ({d['filename']}, {d['size'] / 1024:,.0f} KB)", full["content"],
                           file_name=d["filename"], mime=d["mime"], key=f"{key}{d['doc_id']}")
    if not docs:
        st.caption("No documents to show.")


def _investor_actions(user, claim):
    interest = db.get_interest(claim["claim_id"], user["username"])
    profile = db.get_investor_profile(user["username"])
    a, b = st.columns([1, 1.3], gap="medium")
    with a:
        with st.container(border=True):
            theme.panel_header("Fit with your preferences")
            if not profile:
                st.write("Save your preferences to see how well this claim fits you.")
                if st.button("Set my preferences"):
                    ui.goto("🎯 My Preferences")
            else:
                net = fm.assess_claim(claim)["expected_net_recovery"]
                score, parts = me.calculate_match_score(claim, profile, net)
                theme.pill("🎯", f"{score:.0f}%", "Match score")
                for k, label in me.LABELS.items():
                    st.progress(int(parts[k]), text=f"{label}: {parts[k]:.0f}%")
    with b:
        with st.container(border=True):
            theme.panel_header("Invest in this claim", f"handled by {cfg.FIRM_NAME}")
            if claim["funded_by"] == user["username"] or (claim["status"] != cfg.ST_APPROVED and interest):
                theme.alert_item("green", "You fund this claim", "Follow its milestones in Case progress.")
                documents_section(user, claim, "inv")
            elif interest and interest["status"] == "Pending":
                theme.alert_item("amber", "Request sent", f"{cfg.FIRM_NAME} will contact you. "
                                 f"Your offer: {ui.money(interest['amount'])}.")
            elif interest and interest["status"] == "Access granted":
                theme.alert_item("green", "Full access granted", interest["firm_note"] or
                                 "You can now see the names and the shared documents.")
                documents_section(user, claim, "inv")
            elif claim["status"] != cfg.ST_APPROVED:
                st.write("This claim is no longer open.")
            else:
                if interest:
                    theme.alert_item("red", "Your last request was declined", interest["firm_note"] or "")
                with st.form("interest"):
                    amount = st.number_input("Amount you would invest (PKR)", min_value=0,
                                             max_value=int(claim["funding_required"]),
                                             value=int(claim["funding_required"]), step=500_000)
                    message = st.text_input("Message to the law firm (optional)")
                    if st.form_submit_button("I'm interested"):
                        try:
                            workflow.show_interest(user, claim["claim_id"], amount, message)
                        except workflow.NotAllowed as e:
                            st.error(str(e))
                        else:
                            ui.flash(f"Your interest was sent to {cfg.FIRM_NAME}.")
                            st.rerun()
                st.caption("This is not a payment. No money moves through this system.")


def render(user, claims):
    theme.banner("Claim Analysis", "KYC, risk score, expert assessment and expected return on one page")
    if not claims:
        st.info({cfg.ROLE_SEEKER: "You have no claims yet. Go to Submit Claim.",
                 cfg.ROLE_INVESTOR: "No approved claims are open right now."}.get(user["role"], "No claims yet."))
        return
    claim = ui.pick_claim(claims, "analysis")
    if access.is_seeker(user) and claim["status_note"]:
        theme.alert_item("red" if claim["status"] == cfg.ST_REJECTED else "amber",
                         f"Message from {cfg.FIRM_NAME}", claim["status_note"])
    money = fm.assess_claim(claim)
    _header(user, claim, money, simulate(claim)[1])
    _overview(user, claim, money)
    _score(claim)
    ratings_section(user, claim)
    share = st.slider("Investor's share of the money left after the capital is repaid (%)", 5, 70,
                      cfg.DEFAULT_FUNDER_SHARE)
    _recovery(claim, share)
    _simulation(claim, share)
    progress_section(claim)
    if access.is_investor(user):
        _investor_actions(user, claim)
    st.download_button("📥 Download PDF report", rg.generate_claim_report(claim),
                       file_name=f"{claim['claim_id']}_report.pdf", mime="application/pdf")
    st.caption(cfg.DISCLAIMER)
