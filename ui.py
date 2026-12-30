"""Small display pieces shared by the pages. Colours and fonts all come from theme.py."""
import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import config as cfg
import theme

STATUS_COLORS = {cfg.ST_REVIEW: theme.AMBER, cfg.ST_CHANGES: theme.AMBER, cfg.ST_APPROVED: theme.BLUE,
                 cfg.ST_FUNDED: theme.TEAL, cfg.ST_PROGRESS: theme.TEAL, cfg.ST_SETTLED: theme.POSITIVE,
                 cfg.ST_REJECTED: theme.NEGATIVE, cfg.KYC_VERIFIED: theme.POSITIVE, cfg.KYC_PENDING: theme.AMBER,
                 cfg.KYC_NONE: theme.MUTED, "Access granted": theme.POSITIVE, "Declined": theme.NEGATIVE}


def money(x):
    """Short amount: PKR 15M, PKR 8.5M, PKR 1.2B, PKR 250,000."""
    x = float(x or 0)
    for size, unit in ((1e9, "B"), (1e6, "M")):
        if abs(x) >= size:
            return f"PKR {x / size:,.1f}".removesuffix(".0") + unit
    return f"PKR {x:,.0f}"


def day(iso):
    return pd.to_datetime(iso).strftime("%d %b %Y") if iso else "-"


def badge(text):
    color = STATUS_COLORS.get(text, theme.MUTED)
    return (f'<span style="background:{color}1F;color:{color};font-weight:600;font-size:.78rem;padding:3px 11px;'
            f'border-radius:999px;white-space:nowrap">{html.escape(str(text))}</span>')


def html_block(markup):
    st.markdown(markup, unsafe_allow_html=True)


def firm_box(title, text, tag=""):
    """The highlighted law firm box (client request: MAB Law assessment must stand out)."""
    tag = f'<span style="float:right">{badge(tag)}</span>' if tag else ""
    html_block(
        f'<div style="background:linear-gradient(90deg,#E6F6F3 0%,#F2F9F8 100%);border:2px solid {theme.TEAL};'
        f'border-radius:16px;padding:18px 22px;margin-bottom:12px">{tag}'
        f'<div style="color:{theme.TEAL};font-size:.75rem;font-weight:700;letter-spacing:.08em;'
        f'text-transform:uppercase">⚖️ {html.escape(cfg.FIRM_NAME)}</div>'
        f'<div style="font-size:1.12rem;font-weight:700;color:{theme.TEXT};margin:2px 0 4px">{html.escape(title)}</div>'
        f'<div style="color:{theme.MUTED};font-size:.88rem">{html.escape(text)}</div></div>')


def ai_notice():
    theme.alert_item("amber", "🤖 " + cfg.AI_NOTICE,
                     "Suggested by keyword rules and spaCy from the uploaded document. "
                     "It does not predict who will win.")


def flash(message):
    """Show a success message after the next rerun."""
    st.session_state["_flash"] = message


def show_flash():
    message = st.session_state.pop("_flash", None)
    if message:
        st.success(message)


def goto(page, claim_id=None):
    """Open another page of the sidebar, optionally with a claim already selected."""
    st.session_state["_goto"] = page
    if claim_id:
        st.session_state["selected_claim"] = claim_id
        for k in [k for k in st.session_state if str(k).startswith("pick_")]:
            del st.session_state[k]
    st.rerun()


def pick_claim(claims, key, label="Select a claim"):
    """Claim selector that remembers the claim when the user moves to another page."""
    by_id = {c["claim_id"]: c for c in claims}
    key = f"pick_{key}"
    if st.session_state.get(key) not in by_id:
        st.session_state.pop(key, None)
        if st.session_state.get("selected_claim") in by_id:
            st.session_state[key] = st.session_state["selected_claim"]
    chosen = st.selectbox(label, list(by_id), key=key, format_func=lambda i: (
        f"{i}  ·  {by_id[i]['claimant_name']}  ·  {by_id[i]['claim_type']}  ·  {by_id[i]['status']}"))
    st.session_state["selected_claim"] = chosen
    return by_id[chosen]


def gauge(score, height=260):
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=score, number=dict(font=dict(size=44, color=theme.TEXT)),
        gauge={"axis": {"range": [0, 100], "tickcolor": theme.MUTED},
               "bar": {"color": theme.CYAN, "thickness": 0.28}, "bgcolor": "rgba(0,0,0,0)",
               "steps": [{"range": [0, 50], "color": "rgba(229,72,77,0.30)"},
                         {"range": [50, 65], "color": "rgba(245,158,11,0.32)"},
                         {"range": [65, 80], "color": "rgba(59,130,246,0.30)"},
                         {"range": [80, 100], "color": "rgba(31,184,122,0.35)"}]}))
    fig.update_layout(height=height, margin=dict(l=30, r=30, t=20, b=0))
    return fig


def timeline(status):
    """Status steps of a claim."""
    if status in (cfg.ST_REJECTED, cfg.ST_CHANGES):
        theme.alert_item("red" if status == cfg.ST_REJECTED else "amber", status)
        return
    now = cfg.TIMELINE.index(status)
    for i, (col, stage) in enumerate(zip(st.columns(len(cfg.TIMELINE)), cfg.TIMELINE)):
        with col:
            theme.alert_item("green" if i <= now else "blue", ("✅ " if i <= now else "⬜ ") + stage)


def facts(items, columns=2):
    """Label / value lines in one or two columns."""
    items = [(k, v) for k, v in items if v not in (None, "")]
    half = -(-len(items) // columns)
    for i, col in enumerate(st.columns(columns)):
        with col:
            part = items[i * half:(i + 1) * half]
            for k, v in part:
                html_block(f'<div style="display:flex;justify-content:space-between;gap:14px;padding:6px 2px;'
                           f'border-bottom:1px solid {theme.BORDER};font-size:.88rem">'
                           f'<span style="color:{theme.MUTED}">{html.escape(k)}</span>'
                           f'<b style="text-align:right">{html.escape(str(v))}</b></div>')


def comparison(rows, other_name):
    """Table of one side's ratings against the law firm's ratings."""
    st.dataframe(pd.DataFrame([{"Factor": r["label"], other_name: str(r["other"]), cfg.FIRM_NAME: str(r["firm"]),
                                "Match": r["match"]} for r in rows]),
                 hide_index=True, use_container_width=True,
                 column_config={"Match": st.column_config.ProgressColumn("Match", format="%.0f%%", min_value=0,
                                                                         max_value=100)})
