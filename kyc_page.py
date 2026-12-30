"""KYC: the Investment Seeker enters identity details; the law firm checks them by hand."""
import re

import streamlit as st

import access
import config as cfg
import database as db
import theme
import ui
import workflow

DOC_ID, DOC_ADDRESS = "Identity / registration document", "Proof of address"


def id_problem(party_type, number):
    if party_type == "Individual":
        return None if re.fullmatch(r"\d{5}-\d{7}-\d", number) else "Write the CNIC as 12345-1234567-1."
    return None if re.fullmatch(r"[A-Za-z0-9-]{5,20}", number) else "Enter the SECP registration number or NTN."


def checks(kyc, docs, claims=()):
    """Simple automatic checks that help the reviewer. They do not contact NADRA or SECP."""
    titles = {d["title"] for d in docs}
    names = [c["claimant_name"].lower() for c in claims]
    legal = (kyc["legal_name"] or "").lower()
    out = [("ID number has the right format", id_problem(kyc["party_type"], kyc["id_number"] or "") is None),
           ("Identity document uploaded", DOC_ID in titles),
           ("Proof of address uploaded", DOC_ADDRESS in titles),
           ("Not a politically exposed person", not kyc["is_pep"])]
    if names:
        out.append(("Legal name matches the claimant on every claim", all(legal == n for n in names)))
    return out


def render(user):
    theme.banner("KYC Verification", "Verify who you are, so investors can trust your claim")
    kyc = db.get_kyc(user["username"])
    status = kyc["status"] if kyc else cfg.KYC_NONE

    if status == cfg.KYC_VERIFIED:
        theme.alert_item("green", "KYC verified", f"Checked by {cfg.FIRM_NAME} on {ui.day(kyc['reviewed_at'])}.")
    elif status == cfg.KYC_PENDING:
        theme.alert_item("amber", "KYC under review", f"Sent on {ui.day(kyc['submitted_at'])}. "
                         f"{cfg.FIRM_NAME} will check your details.")
    elif status == cfg.KYC_REJECTED:
        theme.alert_item("red", "KYC rejected", f"{kyc['review_note']} Please correct it and send it again.")
    else:
        theme.alert_item("blue", "KYC not submitted", "Fill in the form below. It takes about two minutes.")

    if kyc:
        with st.container(border=True):
            theme.panel_header("Your details", "only you and the law firm can see them")
            ui.facts([("Type", kyc["party_type"]), ("Legal name", kyc["legal_name"]),
                      ("CNIC / registration no.", access.mask_id(kyc["id_number"])), ("Phone", kyc["phone"]),
                      ("Address", kyc["address"]), ("City", kyc["city"])])
        if status == cfg.KYC_PENDING:
            return
        if status == cfg.KYC_VERIFIED and not st.checkbox("I need to change my details (they will be checked again)"):
            return

    k = kyc or {}
    with st.container(border=True):
        theme.panel_title("KYC form")
        party = st.radio("You are", ["Individual", "Company"], horizontal=True,
                         index=1 if k.get("party_type") == "Company" else 0)
        with st.form("kyc_form"):
            a, b = st.columns(2, gap="medium")
            with a:
                name = st.text_input("Full legal name" if party == "Individual" else "Registered company name",
                                     value=k.get("legal_name", ""))
                number = st.text_input("CNIC (12345-1234567-1)" if party == "Individual"
                                       else "SECP registration number or NTN")
                phone = st.text_input("Phone number", value=k.get("phone", ""))
                source = st.text_input("Main business or source of income", value=k.get("source_of_funds", ""))
            with b:
                address = st.text_input("Address", value=k.get("address", ""))
                city = st.text_input("City", value=k.get("city", ""))
                doc1 = st.file_uploader("CNIC copy" if party == "Individual" else "Certificate of incorporation",
                                        type=["pdf", "png", "jpg", "jpeg"])
                doc2 = st.file_uploader("Proof of address (utility bill or similar)", type=["pdf", "png", "jpg", "jpeg"])
            pep = st.checkbox("I am (or a director is) a politically exposed person", value=bool(k.get("is_pep")))
            true = st.checkbox("These details are true and I allow the law firm to check them.")
            sent = st.form_submit_button("Send for verification")
        if sent:
            name, number, phone = name.strip(), number.strip(), phone.strip()
            problems = [t for bad, t in [
                (not name, "Enter the legal name."), (id_problem(party, number), id_problem(party, number)),
                (not re.fullmatch(r"\+?[\d\s-]{10,16}", phone), "Enter a valid phone number."),
                (not address.strip() or not city.strip(), "Enter the address and city."),
                (doc1 is None, "Upload the identity or registration document."),
                (not true, "Confirm that the details are true.")] if bad]
            if problems:
                st.error(" ".join(problems))
                return
            try:
                db.delete_kyc_documents(user["username"])
                for title, f in ((DOC_ID, doc1), (DOC_ADDRESS, doc2)):
                    if f is not None:
                        workflow.add_document(user, title, f.name, f.getvalue(), kyc=True)
            except workflow.NotAllowed as e:
                st.error(str(e))
                return
            db.save_kyc(user["username"], dict(
                party_type=party, legal_name=name, id_number=number, phone=phone, address=address.strip(),
                city=city.strip(), source_of_funds=source.strip(), is_pep=int(pep)))
            db.audit(user, "KYC submitted")
            ui.flash("Your KYC was sent for verification.")
            st.rerun()
    st.caption("Research prototype: please use sample identity details, not a real CNIC. "
               "The check is done by a person; the system is not connected to NADRA or SECP.")


def render_review(user):
    theme.banner("KYC Approvals", "Check identity details before a claim can reach investors")
    rows = db.get_all_kyc()
    waiting = [r for r in rows if r["status"] == cfg.KYC_PENDING]
    a, b, c = st.columns(3)
    with a:
        theme.pill("⏳", len(waiting), "Waiting for review")
    with b:
        theme.pill("✅", sum(r["status"] == cfg.KYC_VERIFIED for r in rows), "Verified")
    with c:
        theme.pill("⛔", sum(r["status"] == cfg.KYC_REJECTED for r in rows), "Rejected")
    if not rows:
        st.info("Nobody has submitted KYC yet.")
        return
    rows.sort(key=lambda r: r["status"] != cfg.KYC_PENDING)
    by_name = {r["username"]: r for r in rows}
    who = st.selectbox("Select a person", list(by_name),
                       format_func=lambda u: f"{by_name[u]['legal_name']}  ·  {u}  ·  {by_name[u]['status']}")
    k = by_name[who]
    docs = db.get_documents(kyc_username=who)
    claims = [x for x in db.get_all_claims() if x["owner"] == who]

    left, right = st.columns([1.5, 1], gap="medium")
    with left:
        with st.container(border=True):
            theme.panel_header(k["legal_name"], k["status"])
            show = st.toggle("Show full ID number", key=f"show_{who}")
            ui.facts([("Type", k["party_type"]),
                      ("CNIC / registration no.", k["id_number"] if show else access.mask_id(k["id_number"])),
                      ("Phone", k["phone"]), ("Address", k["address"]), ("City", k["city"]),
                      ("Business / income", k["source_of_funds"]), ("Politically exposed", "Yes" if k["is_pep"] else "No"),
                      ("Sent on", ui.day(k["submitted_at"])),
                      ("Claims", ", ".join(x["claim_id"] for x in claims) or "none yet")])
            st.write("")
            for d in docs:
                full = access.open_document(user, d["doc_id"])
                st.download_button(f"📎 {d['title']}: {d['filename']}", full["content"], file_name=d["filename"],
                                   mime=d["mime"], key=f"kd{d['doc_id']}")
                if d["mime"].startswith("image/"):
                    st.image(full["content"], width=320)
    with right:
        with st.container(border=True):
            theme.panel_header("Automatic checks", "help only")
            for text, ok in checks(k, docs, claims):
                theme.alert_item("green" if ok else "amber", ("✅ " if ok else "⚠️ ") + text)
        with st.container(border=True):
            theme.panel_title("Decision")
            if k["reviewed_at"]:
                st.caption(f"Last decision: {k['status']} on {ui.day(k['reviewed_at'])}. {k['review_note'] or ''}")
            note = st.text_input("Note (needed for a rejection)", key=f"kn_{who}")
            c1, c2 = st.columns(2)
            ok = c1.button("Verify", use_container_width=True, disabled=k["status"] == cfg.KYC_VERIFIED)
            no = c2.button("Reject", use_container_width=True, disabled=k["status"] == cfg.KYC_REJECTED)
            if ok or no:
                try:
                    workflow.review_kyc(user, who, approve=ok, note=note)
                except workflow.NotAllowed as e:
                    st.error(str(e))
                else:
                    ui.flash(f"KYC of {k['legal_name']} was {'verified' if ok else 'rejected'}.")
                    st.rerun()
