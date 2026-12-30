"""Submit Claim: upload the case PDF, let the AI fill the form, check every value, submit."""
import json

import streamlit as st

import config as cfg
import database as db
import document_analyzer as da
import risk_engine as risk
import theme
import ui
import workflow

DEFAULTS = {
    "claimant_name": "", "claimant_residence": "", "defendant_name": "", "defendant_residence": "",
    "dispute_nature": "Commercial", "claim_type": cfg.CLAIM_TYPES[0], "case_stage": cfg.CASE_STAGES[0],
    "country": "Pakistan", "province": "Sindh", "city": "", "summary": "",
    "claim_value": 0, "funding_required": 0,
    "legal_merits": 5, "evidence_strength": "Moderate", "defendant_solvency": "Medium",
    "probability_of_recovery": 50, "estimated_duration": 24, "claim_economics": 5, "cost_risk": 5,
    "procedural_risk": 5, "regulatory_risk": 5,
}
PARTS = [k for k, _ in cfg.AMOUNT_PARTS]


def _key(field):
    return f"sc_{field}"


def _init():
    for k, v in {**DEFAULTS, **{f"part_{p}": 0 for p in PARTS}}.items():
        st.session_state.setdefault(_key(k), v)


def _forget_document():
    for k in ("sc_ai", "sc_pdf", "sc_done", "sc_error"):
        st.session_state.pop(k, None)


def _reset():
    st.session_state["upload_round"] = st.session_state.get("upload_round", 0) + 1      # empties the uploader
    for k in [k for k in st.session_state if str(k).startswith("sc_")]:
        del st.session_state[k]


def start_edit(claim):
    """Load a saved claim into the form (used by My Claims)."""
    _reset()
    for k, default in DEFAULTS.items():
        v = claim.get(k)
        if v is None or (isinstance(default, str) and k in ("dispute_nature", "case_stage", "province") and not v):
            v = default
        st.session_state[_key(k)] = int(v) if isinstance(default, int) else v
    parts = json.loads(claim["amount_parts"] or "{}")
    for p in PARTS:
        st.session_state[_key(f"part_{p}")] = int(parts.get(p, 0))
    st.session_state["sc_edit_id"] = claim["claim_id"]


def _apply_suggestions(suggestions):
    for field, s in suggestions.items():
        v = s["value"]
        st.session_state[_key(field)] = int(v) if isinstance(DEFAULTS.get(field), int) else v


def _hint(field):
    """Under a field: the AI value, whether it was changed, and the words behind it."""
    ai = st.session_state.get("sc_ai")
    s = ai["suggestions"].get(field) if ai else None
    if not s:
        return
    now = st.session_state.get(_key(field))
    same = now == s["value"]
    shown = f"{s['value']:,.0f}" if field == "claim_value" else s["value"]
    st.caption(("🤖 AI suggestion kept. " if same else f"✏️ You changed the AI value ({shown}). ") + s["reason"] + ".")


def _upload_step():
    with st.container(border=True):
        theme.panel_header("Step 1 · Upload the case document (optional)", "AI fills the form for you")
        key = f"case_file_{st.session_state.get('upload_round', 0)}"
        up = st.file_uploader("Case document (PDF with readable text)", type=["pdf"], key=key,
                              on_change=lambda: None if st.session_state.get(key) else _forget_document())
        if up is None:
            if not st.session_state.get("sc_ai"):
                st.caption("Without a document you can type all values yourself.")
        elif st.session_state.get("sc_done") != up.file_id:
            with st.spinner("Reading the document…"):
                try:
                    if up.size > cfg.MAX_UPLOAD_MB * 1024 * 1024:
                        raise ValueError(f"The file is larger than {cfg.MAX_UPLOAD_MB} MB.")
                    result = da.analyze_document(up)
                    st.session_state["sc_ai"] = result
                    st.session_state.pop("sc_error", None)
                    _apply_suggestions(result["suggestions"])
                except Exception as exc:
                    st.session_state.pop("sc_ai", None)
                    st.session_state["sc_error"] = str(exc) or "The file could not be read."
            st.session_state["sc_done"] = up.file_id
            st.session_state["sc_pdf"] = (up.name, up.getvalue())
            st.rerun()

        if st.session_state.get("sc_error"):
            st.warning(f"The document could not be analysed: {st.session_state['sc_error']} "
                       "It will still be saved with your claim.")
        ai = st.session_state.get("sc_ai")
        if not ai:
            return
        cols = st.columns(4)
        for col, (icon, n, label) in zip(cols, [("📝", f"{ai['word_count']:,}", "Words read"),
                                                ("💵", len(ai["amounts"]), "Rupee amounts"),
                                                ("📅", len(ai["dates"]), "Dates"),
                                                ("🤖", len(ai["suggestions"]), "Form values suggested")]):
            with col:
                theme.pill(icon, n, label)
        with st.expander("See what the AI found, and the words behind each suggestion"):
            for field, s in ai["suggestions"].items():
                name = da.FIELD_LABELS.get(field, field.replace("_", " ").capitalize())
                value = ui.money(s["value"]) if field == "claim_value" else s["value"]
                theme.report_item(f"{name}: {value}", s["reason"] + ". " + "  |  ".join(s["evidence"]))
            ui.facts([("Amounts", ", ".join(a["text"] for a in ai["amounts"][:6]) or "none"),
                      ("Dates", ", ".join(ai["dates"][:6]) or "none"),
                      ("Clauses", ", ".join(ai["clauses"][:6]) or "none"),
                      ("Organisations (spaCy)", ", ".join(ai["entities"]["ORG"][:5]) or "none"),
                      ("Damages mentioned", "yes" if ai["damages"] else "no"),
                      ("Counterclaim mentioned", "yes" if ai["counterclaims"] else "no")])
            if not ai["used_spacy"]:
                st.info("spaCy is not installed, so only the keyword rules were used. "
                        "Run: pip install -r requirements.txt")


def _details_step():
    with st.container(border=True):
        theme.panel_header("Step 2 · Parties and dispute")
        a, b = st.columns(2, gap="medium")
        with a:
            st.text_input("Claimant name / company", key=_key("claimant_name"))
            _hint("claimant_name")
            st.text_input("Claimant residence (city or address)", key=_key("claimant_residence"))
            st.selectbox("Claim type", cfg.CLAIM_TYPES, key=_key("claim_type"))
            _hint("claim_type")
            st.selectbox("Country (jurisdiction)", ["Pakistan", "Other"], key=_key("country"))
            st.text_input("City", key=_key("city"))
        with b:
            st.text_input("Defendant name / company", key=_key("defendant_name"))
            _hint("defendant_name")
            st.text_input("Defendant residence (city or address)", key=_key("defendant_residence"))
            st.selectbox("Nature of the dispute", cfg.DISPUTE_NATURES, key=_key("dispute_nature"))
            st.selectbox("Province / territory", cfg.PROVINCES, key=_key("province"))
            _hint("province")
            st.selectbox("Current stage of the case", cfg.CASE_STAGES, key=_key("case_stage"))
        st.text_area("Short summary of the case", key=_key("summary"), height=90, max_chars=1500)
        if st.session_state[_key("dispute_nature")] == "Criminal":
            st.warning("Criminal matters are normally not suitable for litigation funding. "
                       f"{cfg.FIRM_NAME} will not be able to approve this claim for investors.")

    with st.container(border=True):
        theme.panel_header("Step 3 · Amounts (PKR)")
        a, b = st.columns(2, gap="medium")
        with a:
            with st.expander("Enter the claim amount in parts (optional)"):
                for k, label in cfg.AMOUNT_PARTS:
                    st.number_input(label, min_value=0, step=100_000, key=_key(f"part_{k}"))
            total = sum(st.session_state[_key(f"part_{p}")] for p in PARTS)
            if total:
                st.session_state[_key("claim_value")] = total
            st.number_input("Total claim amount", min_value=0, step=1_000_000, key=_key("claim_value"),
                            disabled=bool(total))
            if total:
                st.caption(f"Sum of the parts: {ui.money(total)}")
            else:
                _hint("claim_value")
        with b:
            st.number_input("Funding you need", min_value=0, step=500_000, key=_key("funding_required"))
            value, funding = st.session_state[_key("claim_value")], st.session_state[_key("funding_required")]
            if value and funding:
                st.caption(f"Funding is {funding / value * 100:.0f}% of the claim amount.")


def _risk_step():
    with st.container(border=True):
        theme.panel_header("Step 4 · Risk inputs", "check every value" if st.session_state.get("sc_ai") else "")
        a, b = st.columns(2, gap="medium")
        with a:
            st.slider("Legal merits (1 = weak, 10 = very strong)", 1, 10, key=_key("legal_merits"))
            _hint("legal_merits")
            st.select_slider("Evidence strength", ["Weak", "Moderate", "Strong"], key=_key("evidence_strength"))
            _hint("evidence_strength")
            st.select_slider("Defendant's ability to pay (solvency)", ["Low", "Medium", "High"],
                             key=_key("defendant_solvency"))
            _hint("defendant_solvency")
            st.slider("Probability of recovery (%)", 0, 100, key=_key("probability_of_recovery"))
            _hint("probability_of_recovery")
            st.slider("Estimated duration (months)", 6, 120, key=_key("estimated_duration"))
            _hint("estimated_duration")
        with b:
            st.slider("Claim economics (10 = strong)", 1, 10, key=_key("claim_economics"))
            st.slider("Cost risk (10 = low cost risk)", 1, 10, key=_key("cost_risk"))
            if st.session_state.get("sc_ai"):
                st.caption("The AI does not suggest claim economics or cost risk. Please set them yourself.")
            st.slider("Procedural risk (10 = low risk)", 1, 10, key=_key("procedural_risk"))
            _hint("procedural_risk")
            st.slider("Regulatory / conflict risk (10 = low risk)", 1, 10, key=_key("regulatory_risk"))
            _hint("regulatory_risk")


def _form():
    form = {k: st.session_state[_key(k)] for k in DEFAULTS}
    parts = {p: st.session_state[_key(f"part_{p}")] for p in PARTS if st.session_state[_key(f"part_{p}")]}
    form["amount_parts"] = json.dumps(parts) if parts else None
    return form


def _success(user):
    claim = db.get_claim_by_id(st.session_state["submitted_claim"])
    theme.banner("Claim submitted", f"{claim['claim_id']} is now with {cfg.FIRM_NAME} for review")
    a, b = st.columns([1, 1.4], gap="medium")
    with a:
        with st.container(border=True):
            theme.panel_title("Preliminary LFRS score")
            st.plotly_chart(ui.gauge(claim["lfrs_score"]), use_container_width=True)
            st.write(f"**{claim['lfrs_classification']}**")
    with b:
        ui.firm_box("Expert Legal Assessment: pending",
                    f"{cfg.FIRM_NAME} will now give its own rating. You will then see how closely it matches the "
                    "document analysis and your values.", "Pending")
        if "ai" in db.get_ratings(claim["claim_id"]):
            ui.ai_notice()
        kyc = db.get_kyc(user["username"])
        if not kyc or kyc["status"] != cfg.KYC_VERIFIED:
            theme.alert_item("blue", "Next step: KYC", "Investors can only see your claim after your KYC is verified.")
        c1, c2 = st.columns(2)
        if c1.button("Open claim analysis", use_container_width=True):
            st.session_state.pop("submitted_claim")
            ui.goto("🔍 Claim Analysis", claim["claim_id"])
        if c2.button("Submit another claim", use_container_width=True):
            st.session_state.pop("submitted_claim")
            st.rerun()


def render(user):
    if st.session_state.get("submitted_claim"):
        _success(user)
        return

    _init()
    edit_id = st.session_state.get("sc_edit_id")
    theme.banner(f"Change claim {edit_id}" if edit_id else "Submit a New Claim",
                 "Upload the case document, check what the AI filled in, and submit")
    if edit_id:
        note = (db.get_claim_by_id(edit_id) or {}).get("status_note")
        if note:
            theme.alert_item("amber", f"{cfg.FIRM_NAME} asked for changes", note)
        if st.button("Cancel changes"):
            _reset()
            st.rerun()

    ui.firm_box(f"Expert Legal Assessment by {cfg.FIRM_NAME}",
                "Every claim is reviewed by the law firm. After you submit, its lawyers rate the claim themselves and "
                "you see how much their assessment matches the AI-generated one.", "Included with every claim")

    _upload_step()
    _details_step()
    _risk_step()

    with st.container(border=True):
        theme.panel_header("Step 5 · Check and submit")
        form = _form()
        preview = risk.score_claim(form)
        a, b = st.columns([1, 2.2], gap="medium")
        with a:
            theme.pill("🎯", f"{preview['lfrs_score']:.1f} / 100", f"Preliminary LFRS: {preview['classification']}")
        with b:
            if st.session_state.get("sc_ai"):
                ui.ai_notice()
        checked = st.checkbox("I have checked every value, including the ones the AI filled in, and they are correct "
                              "to the best of my knowledge.", key="sc_checked")
        if st.button("Submit claim" if not edit_id else "Save changes and resubmit", disabled=not checked):
            ai = st.session_state.get("sc_ai")
            ai_rating = ai and {
                "factors": {k: s["value"] for k, s in ai["suggestions"].items() if k in db.FACTOR_FIELDS},
                "evidence": {k: {"reason": s["reason"], "evidence": s["evidence"]}
                             for k, s in ai["suggestions"].items()}}
            try:
                claim_id, _ = workflow.submit_claim(user, form, ai=ai_rating, claim_id=edit_id)
                pdf = st.session_state.get("sc_pdf")
                if pdf:
                    workflow.add_document(user, "Case document", pdf[0], pdf[1], claim_id=claim_id)
            except workflow.NotAllowed as e:
                st.error(str(e))
            else:
                _reset()
                st.session_state["submitted_claim"] = claim_id
                st.session_state["selected_claim"] = claim_id
                st.rerun()
        if not checked:
            st.caption("Tick the box to enable the button.")
