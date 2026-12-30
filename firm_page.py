"""Law firm pages: work queue, claim reviews (expert assessment and approval) and investor requests."""
import streamlit as st

import analysis_page
import config as cfg
import database as db
import document_analyzer as da
import financial_model as fm
import home_page
import matching_engine as me
import theme
import ui
import workflow

REVIEWS, KYC, INVESTORS = "⚖️ Claim Reviews", "🪪 KYC Approvals", "🤝 Investor Requests"


def home(user, claims, funders):
    waiting = [c for c in claims if c["status"] == cfg.ST_REVIEW and c["owner"]]
    kyc = [k for k in db.get_all_kyc() if k["status"] == cfg.KYC_PENDING]
    asks = [i for i in db.get_interests() if i["status"] == "Pending"]

    def queue():
        with st.container(border=True):
            theme.panel_header(f"Work queue of {cfg.FIRM_NAME}", f"{len(waiting) + len(kyc) + len(asks)} open")
            for col, n, text, page in zip(st.columns(3), (len(waiting), len(kyc), len(asks)),
                                          ("claims to review", "KYC to check", "investor requests"),
                                          (REVIEWS, KYC, INVESTORS)):
                with col:
                    theme.alert_item("amber" if n else "green", f"{n} {text}")
                    if st.button("Open", key=f"q_{page}", use_container_width=True):
                        ui.goto(page)

    home_page.render(claims, funders, user["full_name"], after_banner=queue)


# ---------------- claim reviews ----------------
def _assessment_form(user, claim, ratings):
    """The law firm's own ratings, starting from its last rating or from neutral values."""
    firm = ratings.get("firm")
    locked = claim["status"] in (cfg.ST_FUNDED, cfg.ST_PROGRESS, cfg.ST_SETTLED) and firm
    cid = claim["claim_id"]
    if locked:
        st.info("This claim is funded, so the assessment is locked.")
        return
    start = firm["factors"] if firm else dict(
        legal_merits=5, evidence_strength="Moderate", defendant_solvency="Medium", probability_of_recovery=50,
        estimated_duration=24, claim_economics=5, cost_risk=5, procedural_risk=5, regulatory_risk=5)
    ui.firm_box("Your expert assessment", "Rate the claim yourself. Your ratings become the official score of the "
                "claim, and the system shows how much they match the AI and the claimant.",
                "Completed" if firm else "Pending")
    if firm and firm["is_demo"]:
        st.caption("The current rating is sample data. Saving the form replaces it with your own rating.")
    see = st.toggle("Show the AI and claimant values while I rate", key=f"see_{cid}",
                    help="Off by default, so your rating is independent.")

    def others(field):
        if see:
            parts = [f"{n}: {ratings[s]['factors'][field]}" for n, s in (("AI", "ai"), ("Claimant", "seeker"))
                     if s in ratings and ratings[s]["factors"].get(field) is not None]
            st.caption(" · ".join(parts))

    with st.form(f"assess_{cid}"):
        a, b = st.columns(2, gap="medium")
        f = {}
        with a:
            f["legal_merits"] = st.slider("Legal merits (10 = very strong)", 1, 10, start["legal_merits"])
            others("legal_merits")
            f["evidence_strength"] = st.select_slider("Evidence strength", ["Weak", "Moderate", "Strong"],
                                                      start["evidence_strength"])
            others("evidence_strength")
            f["defendant_solvency"] = st.select_slider("Defendant solvency", ["Low", "Medium", "High"],
                                                       start["defendant_solvency"])
            others("defendant_solvency")
            f["probability_of_recovery"] = st.slider("Probability of recovery (%)", 0, 100,
                                                     start["probability_of_recovery"])
            others("probability_of_recovery")
            f["estimated_duration"] = st.slider("Estimated duration (months)", 6, 120, start["estimated_duration"])
            others("estimated_duration")
        with b:
            for field, label in (("claim_economics", "Claim economics (10 = strong)"),
                                 ("cost_risk", "Cost risk (10 = low risk)"),
                                 ("procedural_risk", "Procedural risk (10 = low risk)"),
                                 ("regulatory_risk", "Regulatory / conflict risk (10 = low risk)")):
                f[field] = st.slider(label, 1, 10, start[field])
                others(field)
        public = st.text_area("Opinion shown to the claimant and investors (do not write names here)",
                              value=firm["public_note"] if firm else "", height=80, max_chars=800)
        private = st.text_area("Private note (only the law firm sees it)",
                               value=firm["private_note"] if firm else "", height=70, max_chars=2000)
        if st.form_submit_button("Save expert assessment"):
            try:
                r = workflow.save_firm_assessment(user, cid, f, public.strip(), private.strip())
            except workflow.NotAllowed as e:
                st.error(str(e))
            else:
                ui.flash(f"Assessment saved. LFRS by {cfg.FIRM_NAME}: {r['lfrs_score']}.")
                st.rerun()


def _decision(user, claim):
    cid = claim["claim_id"]
    with st.container(border=True):
        theme.panel_header("Decision", claim["status"])
        if not claim["owner"]:
            seekers = [u for u in db.get_users() if u["role"] == cfg.ROLE_SEEKER]
            st.write("This claim is from the first version and is not linked to an account.")
            if seekers:
                who = st.selectbox("Link it to", [u["username"] for u in seekers], key=f"own_{cid}")
                if st.button("Link account"):
                    workflow.assign_owner(user, cid, who)
                    ui.flash(f"{cid} is now linked to {who}.")
                    st.rerun()
        choices = workflow.TRANSITIONS.get(claim["status"], [])
        if not choices:
            st.write("This claim is funded. Its next steps are in the Case File.")
            return
        blockers = workflow.approval_blockers(claim)
        if cfg.ST_APPROVED in choices:
            for b in blockers:
                theme.alert_item("amber", "Needed before approval", b)
            if not blockers:
                theme.alert_item("green", "Ready for approval", "KYC is verified and the assessment is done.")
        note = st.text_area("Message to the Investment Seeker (needed for changes or a rejection)", key=f"note_{cid}",
                            height=80)
        labels = {cfg.ST_APPROVED: "Approve and show to investors", cfg.ST_CHANGES: "Ask for changes",
                  cfg.ST_REJECTED: "Reject", cfg.ST_REVIEW: "Move back to review"}
        for s in choices:
            if st.button(labels[s], key=f"st_{cid}_{s}", use_container_width=True,
                         disabled=s == cfg.ST_APPROVED and bool(blockers)):
                try:
                    workflow.change_status(user, cid, s, note)
                except workflow.NotAllowed as e:
                    st.error(str(e))
                else:
                    ui.flash(f"{cid}: status is now {s}.")
                    st.rerun()


def reviews(user, claims):
    theme.banner("Claim Reviews", f"Expert Legal Assessment by {cfg.FIRM_NAME}")
    if not claims:
        st.info("No claims yet.")
        return
    options = ["To review", "Approved", "Funded and closed", "All"]
    show = st.radio("Show", options, horizontal=True, key="rv_show")
    groups = {"To review": [cfg.ST_REVIEW, cfg.ST_CHANGES], "Approved": [cfg.ST_APPROVED],
              "Funded and closed": [cfg.ST_FUNDED, cfg.ST_PROGRESS, cfg.ST_SETTLED, cfg.ST_REJECTED]}
    shown = [c for c in claims if show == "All" or c["status"] in groups[show]]
    if not shown:
        st.info("No claims in this list.")
        return
    # claims that belong to a real account come first; first-version claims without an account come last
    claim = ui.pick_claim(sorted(shown, key=lambda c: c["owner"] is None), "review")
    ratings = db.get_ratings(claim["claim_id"])

    left, right = st.columns([1.8, 1], gap="medium")
    with right:
        with st.container(border=True):
            theme.panel_header(claim["claim_id"], claim["status"])
            k = db.get_kyc(claim["owner"])
            ui.facts([("Claimant", claim["claimant_name"]), ("Defendant", claim["defendant_name"]),
                      ("Type", claim["claim_type"]), ("Nature", claim["dispute_nature"]),
                      ("Amount", ui.money(claim["claim_value"])), ("Funding", ui.money(claim["funding_required"])),
                      ("City", claim["city"]), ("Stage", claim["case_stage"]),
                      ("Account", claim["owner"] or "not linked"), ("KYC", k["status"] if k else cfg.KYC_NONE)], columns=1)
            if claim["summary"]:
                st.write("")
                st.write(claim["summary"])
            st.write("")
            analysis_page.documents_section(user, claim, "rv")
        if "ai" in ratings:
            with st.expander("What the AI found in the document"):
                for field, e in ratings["ai"]["evidence"].items():
                    theme.report_item(da.FIELD_LABELS.get(field, field.replace("_", " ").capitalize()),
                                      e["reason"] + ". " + "  |  ".join(e["evidence"]))
        _decision(user, claim)
    with left:
        _assessment_form(user, claim, ratings)
        if "firm" in ratings:
            analysis_page.ratings_section(user, claim)


# ---------------- investor requests ----------------
def investors(user, claims, funders):
    theme.banner("Investor Requests", "Decide who gets full access, and record who funds a claim")
    by_id = {c["claim_id"]: c for c in claims}
    rows = [i for i in db.get_interests() if i["claim_id"] in by_id]
    t1, t2 = st.tabs(["Requests", "Find matches for a claim"])
    with t1:
        if not rows:
            st.info("No investor has shown interest yet.")
        rows.sort(key=lambda i: i["status"] != "Pending")
        for i in rows:
            c = by_id[i["claim_id"]]
            key = f"{i['claim_id']}_{i['username']}"
            with st.container(border=True):
                theme.panel_header(f"{i['full_name']} · {i['claim_id']} · {c['claim_type']}",
                                   "Funds this claim" if c["funded_by"] == i["username"] else i["status"])
                a, b = st.columns([1.5, 1], gap="medium")
                with a:
                    ui.facts([("Offer", ui.money(i["amount"])), ("Funding required", ui.money(c["funding_required"])),
                              ("Claim status", c["status"]), ("Sent on", ui.day(i["created_at"]))])
                    if i["message"]:
                        st.caption(f"Message: {i['message']}")
                with b:
                    if c["status"] != cfg.ST_APPROVED:
                        st.caption("The claim is no longer open.")
                    elif i["status"] == "Pending":
                        note = st.text_input("Message to the investor (optional)", key=f"in_{key}")
                        x, y = st.columns(2)
                        yes = x.button("Give full access", key=f"ok_{key}", use_container_width=True)
                        no = y.button("Decline", key=f"no_{key}", use_container_width=True)
                        if yes or no:
                            workflow.decide_interest(user, i["claim_id"], i["username"], yes, note)
                            ui.flash("Full access was given." if yes else "The request was declined.")
                            st.rerun()
                        st.caption("Full access shows the names and the documents you share with investors.")
                    elif i["status"] == "Access granted":
                        if st.button("Mark claim as funded by this investor", key=f"fd_{key}"):
                            try:
                                workflow.fund_claim(user, i["claim_id"], i["username"])
                            except workflow.NotAllowed as e:
                                st.error(str(e))
                            else:
                                ui.flash(f"{i['claim_id']} is marked as funded.")
                                st.rerun()
                        st.caption("This records the decision. No money moves in this system.")
    with t2:
        if not claims or not funders:
            st.info("At least one claim and one investor with saved preferences are needed.")
            return
        claim = ui.pick_claim(claims, "match")
        matches = me.find_best_matches(claim, funders, fm.assess_claim(claim)["expected_net_recovery"])
        db.save_matches([(claim["claim_id"], m["funder"]["funder_id"], m["match_score"], m["breakdown"])
                         for m in matches])
        for m in matches:
            f = m["funder"]
            with st.container(border=True):
                theme.panel_header(f"{f['funder_name']} · {m['match_score']:.0f}% match",
                                   f"up to {ui.money(f['max_investment'])}")
                for col, (k, label) in zip(st.columns(5), me.LABELS.items()):
                    with col:
                        st.progress(int(m["breakdown"][k]), text=f"{label} {m['breakdown'][k]:.0f}%")
