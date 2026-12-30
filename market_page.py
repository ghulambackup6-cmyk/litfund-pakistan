"""Capital Market: what a case can do to a share price, and how claims compare with market investments."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import analysis_page
import config as cfg
import market_model as mm
import monte_carlo as mc
import theme
import ui

TYPED = "Type the values myself"


def _style(fig, height, x="", y=""):
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=10, b=8), xaxis_title=x, yaxis_title=y,
                      legend=dict(orientation="h", y=1.12, x=0))
    return fig


def _share_price(claims):
    st.caption("If a company listed on the stock exchange is part of a case, the judgment can move its share price. "
               "This page estimates by how much.")
    a, b = st.columns([1, 1.5], gap="medium")
    with a:
        with st.container(border=True):
            theme.panel_title("Inputs")
            by_id = {c["claim_id"]: c for c in claims}
            pick = st.selectbox("Case", [*by_id, TYPED],
                                format_func=lambda i: i if i == TYPED else f"{i} · {by_id[i]['claim_type']}")
            c = by_id.get(pick)
            side = st.radio("The listed company is the", ["Claimant", "Defendant"], horizontal=True)
            price = st.number_input("Current share price (PKR)", min_value=0.01, value=100.0, step=1.0)
            shares = st.number_input("Shares in issue (million)", min_value=0.1, value=50.0, step=1.0) * 1e6
            value = st.number_input("Claim amount (PKR million)", min_value=0.1, key=f"mk_v_{pick}", step=1.0,
                                    value=max(float(c["claim_value"]) / 1e6, 0.1) if c else 100.0) * 1e6
            p = st.slider("Chance that the claim succeeds (%)", 1, 99, key=f"mk_p_{pick}",
                          value=min(max(int(c["probability_of_recovery"]), 1), 99) if c else 60)
            share = st.slider("Investor's share of the claim (%)", 0, 70, cfg.DEFAULT_FUNDER_SHARE,
                              disabled=side == "Defendant")
            vol = st.slider("Yearly volatility of the share (%)", 5, 80, 30,
                            help="Only used for the simulated price chart.")
            st.caption("Price, shares and volatility are typed by you. No live market data is used.")
    impact = mm.share_price_impact(side.lower(), price, shares, value, p / 100, share / 100)
    win, lose = impact["succeeds"], impact["fails"]
    with b:
        x, y, z = st.columns(3)
        for col, icon, r, label in ((x, "📈" if win["change"] >= 0 else "📉", win, "if the claim succeeds"),
                                    (y, "📈" if lose["change"] >= 0 else "📉", lose, "if the claim fails")):
            with col:
                theme.pill(icon, f"{r['percent']:+.2f}%", f"PKR {r['price']:,.2f} {label}")
        with z:
            theme.pill("🏛️", ui.money(price * shares), "Market value today")
        with st.container(border=True):
            theme.panel_header("Simulated share price around the judgment", "illustration, not a forecast")
            t, won, lost = mm.price_paths(price, impact, vol / 100)
            fig = go.Figure()
            for paths, color, rgb, name in ((won, theme.POSITIVE, "31,184,122", "Claim succeeds"),
                                            (lost, theme.NEGATIVE, "229,72,77", "Claim fails")):
                lo, hi = np.percentile(paths, [10, 90], axis=0)
                fig.add_trace(go.Scatter(x=np.r_[t, t[::-1]], y=np.r_[hi, lo[::-1]], fill="toself", hoverinfo="skip",
                                         fillcolor=f"rgba({rgb},0.12)", line=dict(width=0), showlegend=False))
                fig.add_trace(go.Scatter(x=t, y=paths[0], line=dict(color=color, width=2), name=name))
            fig.add_vline(x=60, line_dash="dot", line_color=theme.MUTED, annotation_text="Judgment")
            st.plotly_chart(_style(fig, 300, "Trading days", "PKR per share"), use_container_width=True)
        with st.container(border=True):
            theme.panel_header("Price change for every chance of success")
            ps = np.arange(1, 100)
            runs = [mm.share_price_impact(side.lower(), price, shares, value, q / 100, share / 100) for q in ps]
            fig = go.Figure([
                go.Scatter(x=ps, y=[r["succeeds"]["percent"] for r in runs], name="Claim succeeds",
                           line=dict(color=theme.POSITIVE)),
                go.Scatter(x=ps, y=[r["fails"]["percent"] for r in runs], name="Claim fails",
                           line=dict(color=theme.NEGATIVE))])
            fig.add_vline(x=p, line_color=theme.CYAN, annotation_text="Your input")
            st.plotly_chart(_style(fig, 230, "Chance of success (%)", "Price change (%)"), use_container_width=True)
    a, n = impact["amount_at_stake"], shares
    with st.expander("How this is calculated"):
        st.write(f"The market has already priced the expected result, so only the surprise moves the price. "
                 f"Amount at stake A = {ui.money(a)}, shares N = {n / 1e6:,.1f} million, chance p = {p}%. "
                 f"The change per share is ±(1 − p) × A ÷ N when the claim succeeds and ∓p × A ÷ N when it fails. "
                 "Tax, costs, timing, appeals and market mood are left out.")


def _asset_class(claims):
    st.caption("Each claim is treated like an investment: how much could it return per year, and how risky is that?")
    a, b, c, d = st.columns(4)
    rf = a.number_input("Risk-free rate, e.g. T-bill (% per year)", 0.0, 50.0, 11.0, 0.5)
    ir = b.number_input("Stock index: expected return (% per year)", -20.0, 80.0, 18.0, 0.5)
    iv = c.number_input("Stock index: volatility (% per year)", 1.0, 80.0, 22.0, 0.5)
    share = d.slider("Investor's share (%)", 5, 70, cfg.DEFAULT_FUNDER_SHARE, key="mk_share")
    st.caption("The three market figures are examples. Please enter current values from SBP and PSX.")
    rows = []
    for x in claims:
        net, s = analysis_page.simulate(x, share)
        v = mm.asset_view(s, net, x["funding_required"], x["estimated_duration"], rf)
        rows.append({"Claim": x["claim_id"], "Type": x["claim_type"], "LFRS": x["lfrs_score"],
                     "Return % per year": v["return"], "Risk % per year": v["risk"],
                     "Chance of loss %": v["prob_loss"], "Sharpe ratio": v["sharpe"]})
    df = pd.DataFrame(rows)
    with st.container(border=True):
        theme.panel_header("Risk and return: claims against the market")
        fig = go.Figure(go.Scatter(
            x=df["Risk % per year"], y=df["Return % per year"], mode="markers+text", text=df["Claim"],
            textposition="top center", name="Claims", marker=dict(
                size=15, color=df["LFRS"], cmin=0, cmax=100, colorbar=dict(title="LFRS", thickness=10),
                colorscale=[[0, theme.NEGATIVE], [0.5, theme.AMBER], [0.65, theme.BLUE], [1, theme.POSITIVE]])))
        fig.add_trace(go.Scatter(x=[iv], y=[ir], mode="markers+text", text=["Stock index"], name="Stock index",
                                 textposition="bottom center", marker=dict(symbol="diamond", size=16, color=theme.PURPLE)))
        fig.add_trace(go.Scatter(x=[0], y=[rf], mode="markers+text", text=["Risk-free"], name="Risk-free",
                                 textposition="middle right", marker=dict(symbol="square", size=13, color=theme.MUTED)))
        top = max(df["Risk % per year"].max(), iv) * 1.1
        fig.add_trace(go.Scatter(x=[0, top], y=[rf, rf + (ir - rf) / iv * top], mode="lines", name="Market line",
                                 line=dict(dash="dot", color=theme.PURPLE)))
        st.plotly_chart(_style(fig, 400, "Risk (% per year)", "Expected return (% per year)"),
                        use_container_width=True)
        st.caption("Claims above the dotted line pay more per unit of risk than the stock index, on the model's "
                   "assumptions. The recovery chances are judgements, so treat this as a comparison, not a promise.")
    st.dataframe(df.sort_values("Sharpe ratio", ascending=False), hide_index=True, use_container_width=True,
                 column_config={k: st.column_config.NumberColumn(format="%.1f") for k in df.columns[2:6]}
                 | {"Sharpe ratio": st.column_config.NumberColumn(format="%.2f")})


@st.cache_data(show_spinner=False)
def _portfolio(rows, share, correlation):
    r = mc.simulate_portfolio(rows, share, correlation=correlation)
    return {k: r[k] for k in ("net", "funding", "mean", "std", "prob_loss", "var95", "roi")}


def _diversification(claims):
    st.caption("One case is won or lost. Several cases together are less extreme, unless they share the same risk.")
    ids = [c["claim_id"] for c in claims]
    a, b, c = st.columns([2, 1, 1])
    chosen = a.multiselect("Claims in the portfolio", ids, default=ids[:8])
    share = b.slider("Investor's share (%)", 5, 70, cfg.DEFAULT_FUNDER_SHARE, key="dv_share")
    corr = c.slider("Shared risk between claims", 0.0, 0.8, 0.2, 0.1,
                    help="0 = fully independent cases. Higher = same court, sector or economy.")
    if not chosen:
        st.info("Choose at least one claim.")
        return
    rows = tuple((x["claim_value"], x["funding_required"], x["probability_of_recovery"] / 100,
                  x["estimated_duration"], x["defendant_solvency"]) for x in claims if x["claim_id"] in chosen)
    r = _portfolio(rows, share / 100, corr)
    for col, item in zip(st.columns(4), [
            ("🏦", ui.money(r["funding"]), "Capital invested"),
            ("📈", f"{r['roi'] * 100:.0f}%", "Expected ROI"),
            ("📉", f"{r['prob_loss'] * 100:.0f}%", "Chance that the portfolio loses"),
            ("🛑", ui.money(r["var95"]), "VaR 95%")]):
        with col:
            theme.pill(*item)
    x, y = st.columns(2, gap="medium")
    with x:
        with st.container(border=True):
            theme.panel_header("Portfolio result", "4,000 runs")
            fig = go.Figure(go.Histogram(x=r["net"] / 1e6, nbinsx=40, marker_color=theme.BLUE))
            fig.add_vline(x=0, line_dash="dash", line_color=theme.MUTED, annotation_text="Break-even")
            st.plotly_chart(_style(fig, 290, "Net result (PKR M)", "Runs"), use_container_width=True)
    with y:
        with st.container(border=True):
            theme.panel_header("Risk per rupee as claims are added")
            fig = go.Figure()
            for rho, name, color in ((0.0, "Independent claims", theme.CYAN), (corr, f"Shared risk {corr:.1f}", theme.AMBER)):
                sims = [_portfolio(rows[:n], share / 100, rho) for n in range(1, len(rows) + 1)]
                fig.add_trace(go.Scatter(x=list(range(1, len(rows) + 1)), name=name, line=dict(color=color),
                                         y=[s["std"] / s["funding"] * 100 for s in sims], mode="lines+markers"))
            fig.update_xaxes(dtick=1)
            st.plotly_chart(_style(fig, 290, "Number of claims", "Risk (% of capital)"), use_container_width=True)


def render(user, claims):
    theme.banner("Capital Market", "Litigation claims and the stock market, side by side")
    t1, t2, t3 = st.tabs(["Share Price Impact", "Claims as an Investment", "Diversification"])
    with t1:
        _share_price(claims)
    for tab, page in ((t2, _asset_class), (t3, _diversification)):
        with tab:
            page(claims) if claims else st.info("No claims to compare yet.")
    st.caption("Indicative estimates for research. Not a prediction and not investment advice. Offering such products to "
               "the public would need SECP clearance.")
