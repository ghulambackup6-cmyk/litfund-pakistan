"""Portfolio Analytics: capital, expected recovery, concentration, and the claim charts (report, 3.27 and 3.35.8)."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import analytics_page
import config as cfg
import database as db
import financial_model as fm
import risk_engine as risk
import theme
import ui


def concentration(values):
    """Herfindahl-Hirschman Index, 0 to 10,000. Above 2,500 is usually called highly concentrated."""
    total = sum(values)
    return sum((v / total) ** 2 for v in values) * 10_000 if total else 0.0


def _capital(claims):
    df = pd.DataFrame([{**c, "expected": fm.assess_claim(c)["expected_recovery"]} for c in claims])
    funded = df[df["status"].isin([cfg.ST_FUNDED, cfg.ST_PROGRESS, cfg.ST_SETTLED]) & df["funded_amount"].notna()]
    released = sum(m["released"] or 0 for m in db.get_milestones())
    need = df["funding_required"].sum()
    weighted = (df["lfrs_score"] * df["funding_required"]).sum() / need if need else 0
    hhi = concentration(df["funding_required"])
    for row in ([("🏦", ui.money(funded["funded_amount"].sum()), "Capital committed"),
                 ("🚚", ui.money(released), "Capital released by milestones"),
                 ("💵", ui.money(funded["expected"].sum()), "Expected recovery of funded claims")],
                [("🎯", f"{weighted:.1f}", "LFRS weighted by funding"),
                 ("🧭", f"{hhi:,.0f}", "Concentration (HHI): " + ("high" if hhi > 2500 else "acceptable")),
                 ("⏳", f"{df['estimated_duration'].mean():.0f} months", "Average duration")]):
        for col, item in zip(st.columns(3), row):
            with col:
                theme.pill(*item)
    a, b = st.columns(2, gap="medium")
    with a:
        with st.container(border=True):
            theme.panel_header("Funding by claim type (PKR M)")
            t = (df.groupby("claim_type")["funding_required"].sum() / 1e6).sort_values()
            fig = go.Figure(go.Bar(x=t.values, y=t.index, orientation="h", marker_color=theme.CYAN,
                                   text=[f"{v:,.1f}" for v in t.values]))
            fig.update_layout(height=300, margin=dict(l=8, r=8, t=6, b=8))
            st.plotly_chart(fig, use_container_width=True, key="pf_type")
    with b:
        with st.container(border=True):
            theme.panel_header("Funding by province")
            g = df.assign(province=df["province"].fillna("Not recorded")).groupby("province")["funding_required"].sum()
            fig = go.Figure(go.Pie(labels=g.index, values=g.values, hole=0.6))
            fig.update_layout(height=300, margin=dict(l=8, r=8, t=6, b=8), legend=dict(orientation="v", x=1, y=0.5))
            st.plotly_chart(fig, use_container_width=True, key="pf_prov")
    with st.container(border=True):
        theme.panel_header("Claims by status")
        s = df["status"].value_counts().reindex(cfg.STATUSES).fillna(0)
        fig = go.Figure(go.Bar(x=s.index, y=s.values, marker_color=[ui.STATUS_COLORS[x] for x in s.index]))
        fig.update_layout(height=260, margin=dict(l=8, r=8, t=6, b=8), yaxis_title="Claims")
        st.plotly_chart(fig, use_container_width=True, key="pf_status")


def render(claims):
    theme.banner("Portfolio Analytics", "Capital, concentration and risk across all claims")
    if not claims:
        st.info("No claims yet.")
        return
    t1, t2 = st.tabs(["Capital and concentration", "Risk factors across claims"])
    with t1:
        _capital(claims)
    with t2:
        analytics_page.render(claims, risk.calculate_lfrs, risk.WEIGHTS, banner=False)
