"""Case File: funding released by milestones, a data room with access rules, and the audit trail."""
import html

import pandas as pd
import streamlit as st

import access
import config as cfg
import database as db
import theme
import ui
import workflow


def _milestones(user, claim):
    done = db.get_milestones(claim["claim_id"])
    total = claim["funded_amount"] or claim["funding_required"]
    a, b, c = st.columns(3)
    a.metric("Funding", ui.money(total))
    b.metric("Released so far", ui.money(sum(d["released"] for d in done.values())))
    c.metric("Stages complete", f"{len(done)} / {len(cfg.MILESTONES)}")
    st.progress(sum(p for i, (_, p) in enumerate(cfg.MILESTONES) if i in done) / 100)
    running = claim["status"] in (cfg.ST_FUNDED, cfg.ST_PROGRESS)
    with st.container(border=True):
        theme.panel_title("Stages and funding release")
        for i, (name, pct) in enumerate(cfg.MILESTONES):
            x, y, z = st.columns([2.4, 1.6, 1.2])
            x.write(("✅ " if i in done else "⬜ ") + name)
            y.write(f"{pct}% ({ui.money(total * pct / 100)})")
            if i in done:
                z.caption(f"Done on {ui.day(done[i]['completed_at'])}")
            elif access.is_firm(user) and running and i == len(done):
                if z.button("Mark complete", key=f"ms_{claim['claim_id']}_{i}"):
                    try:
                        workflow.complete_milestone(user, claim["claim_id"], i)
                    except workflow.NotAllowed as e:
                        st.error(str(e))
                    else:
                        ui.flash(f"{name} is complete. {pct}% of the funding is recorded as released.")
                        st.rerun()
    if not running and claim["status"] != cfg.ST_SETTLED:
        st.info("The stages start after the claim is marked as funded.")
    st.caption("Funding is released in tranches as each stage is reached. The split is an illustrative default, not a "
               "legal term. The system records the release; it does not move money.")


def _data_room(user, claim):
    docs = access.visible_documents(user, claim)
    with st.container(border=True):
        theme.panel_header("Documents", f"{len(docs)} available to you")
        for d in docs:
            x, y = st.columns([1.5, 1], gap="medium")
            full = access.open_document(user, d["doc_id"])
            with x:
                st.download_button(f"📎 {d['title']}: {d['filename']}", full["content"], file_name=d["filename"],
                                   mime=d["mime"], key=f"cf{d['doc_id']}")
                st.caption(f"Added by {d['uploaded_by']} on {ui.day(d['uploaded_at'])}, {d['size'] / 1024:,.0f} KB")
            with y:
                if access.is_firm(user):
                    vis = st.selectbox("Who can open it", cfg.VISIBILITIES, key=f"vis{d['doc_id']}",
                                       index=cfg.VISIBILITIES.index(d["visibility"]))
                    if vis != d["visibility"]:
                        workflow.share_document(user, d["doc_id"], vis)
                        ui.flash(f"Access to {d['title']} was changed.")
                        st.rerun()
                else:
                    ui.html_block(f'<div style="color:{theme.MUTED};font-size:.85rem;padding-top:8px">🔒 '
                                  f'{html.escape(d["visibility"])}</div>')
        if not docs:
            st.caption("No documents yet.")

    with st.form("add_doc", clear_on_submit=True):
        theme.panel_title("Add a document")
        title = st.text_input("Title (for example: Invoice, Legal notice, Court order)")
        f = st.file_uploader("File (PDF, PNG or JPG)", type=["pdf", "png", "jpg", "jpeg"])
        vis = (st.selectbox("Who can open it", cfg.VISIBILITIES, index=1) if access.is_firm(user) else None)
        if st.form_submit_button("Upload"):
            if not title.strip() or f is None:
                st.error("Enter a title and choose a file.")
            else:
                try:
                    workflow.add_document(user, title.strip(), f.name, f.getvalue(), claim["claim_id"], visibility=vis)
                except workflow.NotAllowed as e:
                    st.error(str(e))
                else:
                    ui.flash("The document was added.")
                    st.rerun()


def _audit(claim):
    rows = db.get_audit(claim["claim_id"])
    if not rows:
        st.caption("Nothing recorded for this claim yet.")
        return
    st.dataframe(pd.DataFrame(rows)[["at", "username", "role", "action", "detail"]].rename(
        columns={"at": "Time", "username": "User", "role": "Role", "action": "Action", "detail": "Detail"}),
        hide_index=True, use_container_width=True)
    st.caption("Entries cannot be changed or deleted.")


def render(user, claims):
    theme.banner("Case File", "Milestone tracking and a permissioned data room")
    if not claims:
        st.info("No claims yet.")
        return
    claim = ui.pick_claim(claims, "casefile")
    names = ["Milestones", "Data Room"] + (["Audit Trail"] if access.is_firm(user) else [])
    tabs = st.tabs(names)
    with tabs[0]:
        _milestones(user, claim)
    with tabs[1]:
        _data_room(user, claim)
    if access.is_firm(user):
        with tabs[2]:
            _audit(claim)
