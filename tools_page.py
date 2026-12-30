"""Research tools for the law firm: risk, funding, Monte Carlo, sensitivity and case simulation."""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import config as cfg
import financial_model as fm
import monte_carlo as mc
import risk_engine as re
import theme
import ui


def risk_page(claims):
    theme.banner("Litigation Finance Risk Score", "LFRS gauge, factor breakdown and explainability")

    if not claims:
        st.info("No claims yet.")
    else:
        claim = ui.pick_claim(claims, "risk")

        col1, col2 = st.columns([1, 2], gap="medium")

        with col1:
            with st.container(border=True):
                theme.panel_title(f"LFRS Score · {claim['claim_id']}")
                st.plotly_chart(ui.gauge(claim["lfrs_score"], 280), use_container_width=True)
                st.write(f"**Classification:** {claim['lfrs_classification']}")

        with col2:
            result = re.score_claim(claim)

            with st.container(border=True):
                theme.panel_title("Risk Factor Breakdown")
                factor_df = pd.DataFrame(
                    [(re.FACTOR_LABELS[k], v) for k, v in result["factor_scores"].items()], columns=["Factor", "Score (0-10)"]
                )
                fig2 = px.bar(factor_df, x="Factor", y="Score (0-10)", range_y=[0, 10])
                fig2.update_layout(height=280)
                st.plotly_chart(fig2, use_container_width=True)

        e1, e2 = st.columns(2, gap="medium")
        with e1:
            with st.container(border=True):
                theme.panel_title("✅ Positive Factors")
                for f in result["explanation"]["positive_factors"] or ["None"]:
                    st.write(f"- {f}")
        with e2:
            with st.container(border=True):
                theme.panel_title("⚠️ Negative Factors")
                for f in result["explanation"]["negative_factors"] or ["None"]:
                    st.write(f"- {f}")

        # ---------- Score uncertainty (Monte Carlo) ----------
        unc = mc.lfrs_uncertainty(result["factor_scores"], re.WEIGHTS)
        if unc is not None:
            with st.container(border=True):
                theme.panel_title("Score Uncertainty (Monte Carlo)")
                st.caption("Factor scores and weights are expert judgements, so they are not exact. "
                           "This shows the range the LFRS could take if each factor were off by about "
                           "one point and the weights varied slightly.")
                u1, u2, u3 = st.columns(3)
                with u1:
                    theme.pill("🎯", f"{unc['base']:.1f}", "LFRS (point estimate)")
                with u2:
                    theme.pill("↔️", f"{unc['p05']:.1f} to {unc['p95']:.1f}", "90% range")
                with u3:
                    top_band = max(unc["band_probs"], key=unc["band_probs"].get)
                    theme.pill("📊", f"{unc['band_probs'][top_band]*100:.0f}%", f"Chance of band: {top_band}")

                h1, h2 = st.columns(2, gap="medium")
                with h1:
                    fh = px.histogram(x=unc["scores"], nbins=40)
                    fh.add_vline(x=unc["base"], line_color=theme.CYAN, annotation_text="Point estimate")
                    fh.update_layout(height=300, xaxis_title="Simulated LFRS",
                                     yaxis_title="Simulations", showlegend=False)
                    st.plotly_chart(fh, use_container_width=True)
                with h2:
                    bp = pd.DataFrame({"Band": list(unc["band_probs"].keys()),
                                       "Probability (%)": [v * 100 for v in unc["band_probs"].values()]})
                    fb = px.bar(bp, x="Band", y="Probability (%)", text_auto=".0f")
                    fb.update_layout(height=300, xaxis_title="LFRS band", yaxis_range=[0, 100])
                    st.plotly_chart(fb, use_container_width=True)
                if unc["band_probs"][top_band] < 0.7:
                    st.warning("The score sits close to a band boundary. Treat the classification as uncertain.")


def funding_page(claims):
    theme.banner("Funding & Recovery Assessment", "Scenario analysis, suitability and recovery distribution")

    if not claims:
        st.info("No claims yet.")
        return
    claim = ui.pick_claim(claims, "funding")
    share = st.slider("Investor's share of the money left after the capital is repaid (%)", 5, 70,
                      cfg.DEFAULT_FUNDER_SHARE)
    money = fm.assess_claim(claim, share / 100)
    scenarios = money["scenarios"]

    scenario_df = pd.DataFrame(scenarios).T.reset_index().rename(columns={
        "index": "Scenario", "probability_of_recovery": "Recovery chance (%)", "duration_months": "Duration (months)",
        "expected_recovery": "Expected recovery", "costs": "Costs", "expected_net_recovery": "Expected net recovery",
        "funder_receives": "Investor receives", "claimant_receives": "Claimant receives"})
    with st.container(border=True):
        theme.panel_title("Expected Net Recovery by Scenario (PKR)")
        fig = px.bar(scenario_df, x="Scenario", y="Expected net recovery", text_auto=True)
        fig.update_layout(height=320)
        st.plotly_chart(fig, use_container_width=True)

    with st.container(border=True):
        theme.panel_title("Scenario Details")
        st.dataframe(scenario_df, use_container_width=True, hide_index=True)
        st.caption("Base uses the claim's own recovery chance and duration. Optimistic closes 60% of the gap to "
                   "certainty in 0.7 of the time. Pessimistic halves the chance and takes 1.5 times as long.")
    theme.pill("🎯", money["suitability"], "Funding suitability (Base scenario)")

    with st.container(border=True):
        theme.panel_title("Alternative Return Structures")
        returns = fm.calculate_return_scenarios(money["expected_recovery"], claim["funding_required"])
        st.table(pd.DataFrame(list(returns.items()), columns=["Structure", "Estimated Return (PKR)"]))

    with st.container(border=True):
        theme.panel_title("Settlement & Recovery Distribution")
        recovery = st.number_input("Actual or assumed recovery (PKR)", min_value=0.0, step=1_000_000.0,
                                   value=float(money["expected_recovery"]), key=f"rec_{claim['claim_id']}")
        split = fm.waterfall(recovery, claim["funding_required"], share / 100)
        a, b, c = st.columns(3)
        a.metric("Investor's capital repaid", ui.money(split["capital_repaid"]))
        b.metric("Investor's profit share", ui.money(split["funder_profit"]))
        c.metric("Claimant receives", ui.money(split["claimant"]))
        if split["funder_net"] < 0:
            st.warning(f"The investor would lose {ui.money(-split['funder_net'])}: the recovery is below the capital.")
        fig = px.pie(names=["Capital repaid", "Investor's profit", "Claimant"], hole=0.55,
                     values=[split["capital_repaid"], split["funder_profit"], split["claimant"]])
        fig.update_layout(height=300)
        st.plotly_chart(fig, use_container_width=True)
        st.caption("The capital is repaid first, then the investor takes its share of what is left. "
                   "The Monte Carlo model uses the same order.")


def monte_carlo_page(claims):
    theme.banner("Monte Carlo Simulation",
                 "Thousands of simulated outcomes for an investor's return on one claim")

    if not claims:
        st.info("No claims yet.")
    else:
        claim = ui.pick_claim(claims, "mc")

        with st.container(border=True):
            theme.panel_title("Simulation Settings")
            s1, s2, s3 = st.columns(3)
            with s1:
                n_sims = st.select_slider("Number of simulations",
                                          [1000, 5000, 10000, 25000, 50000], value=10000)
                seed = st.number_input("Random seed (same seed = same result)", 0, 999999, 42)
            with s2:
                win_prob = st.slider("Probability of winning (%)", 1, 99,
                                     min(max(int(claim["probability_of_recovery"]), 1), 99))
                funder_share = st.slider("Investor's share of proceeds after costs (%)", 5, 70, cfg.DEFAULT_FUNDER_SHARE)
            with s3:
                duration = st.slider("Expected duration (months)", 6, 120,
                                     int(claim["estimated_duration"]))
                st.caption(f"Defendant solvency (from claim): **{claim['defendant_solvency']}**")

        sim = mc.run_simulation(
            claim_value=claim["claim_value"],
            funding_required=claim["funding_required"],
            win_probability=win_prob / 100,
            duration_months=duration,
            solvency=claim["defendant_solvency"],
            funder_share=funder_share / 100,
            n=n_sims,
            seed=int(seed),
        )
        sm = sim["summary"]

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            theme.pill("💵", f"{sm['mean_net']/1e6:,.1f}M", "Expected net profit (PKR)")
        with k2:
            theme.pill("📉", f"{sm['prob_loss']*100:.1f}%", "Probability of loss")
        with k3:
            theme.pill("🛑", f"{sm['var95']/1e6:,.1f}M", "VaR 95% (worst 5% case, PKR)")
        with k4:
            theme.pill("📈", f"{sm['median_roi']*100:.0f}%", "Median ROI")

        g1, g2 = st.columns(2, gap="medium")
        with g1:
            with st.container(border=True):
                theme.panel_title("Distribution of Investor Net Profit (PKR M)")
                f = px.histogram(x=sim["net"] / 1e6, nbins=60)
                f.add_vline(x=0, line_dash="dash", line_color="#6B8189",
                            annotation_text="Break-even")
                f.add_vline(x=sm["mean_net"] / 1e6, line_color=theme.CYAN,
                            annotation_text="Mean")
                f.add_vline(x=sm["var95"] / 1e6, line_color=theme.NEGATIVE,
                            annotation_text="VaR 95%")
                f.update_layout(height=340, xaxis_title="Net profit (PKR M)",
                                yaxis_title="Simulations", showlegend=False)
                st.plotly_chart(f, use_container_width=True)
        with g2:
            with st.container(border=True):
                theme.panel_title("Expected ROI vs Win Probability")
                sweep = mc.sweep_win_probability(
                    claim["claim_value"], claim["funding_required"], duration,
                    claim["defendant_solvency"], funder_share / 100)
                sweep_df = pd.DataFrame(sweep)
                sweep_df["win_pct"] = sweep_df["win_probability"] * 100
                sweep_df["roi_pct"] = sweep_df["mean_roi"] * 100
                f = go.Figure()
                f.add_trace(go.Scatter(x=sweep_df["win_pct"], y=sweep_df["roi_pct"],
                                       mode="lines+markers", name="Mean ROI (%)"))
                f.add_hline(y=0, line_dash="dash", line_color="#6B8189")
                f.add_vline(x=win_prob, line_color=theme.CYAN, annotation_text="Your input")
                f.update_layout(height=340, xaxis_title="Probability of winning (%)",
                                yaxis_title="Mean ROI (%)")
                st.plotly_chart(f, use_container_width=True)
                be = mc.breakeven_probability(sweep)
                if be is not None:
                    st.caption(f"The investor breaks even at roughly a **{be*100:.0f}%** chance of winning or higher.")

        with st.container(border=True):
            theme.panel_title("Summary Statistics")
            stats = pd.DataFrame({
                "Measure": [
                    "Simulations", "Share of runs won", "Mean net profit (PKR)",
                    "Median net profit (PKR)", "Std. deviation (PKR)",
                    "Probability of loss", "VaR 95% (PKR)",
                    "Expected shortfall / CVaR 95% (PKR)", "Best 5% outcome (PKR)",
                    "Mean ROI", "Median ROI", "Chance ROI is at least 100%",
                    "Median annualised return", "Mean duration (months)",
                ],
                "Value": [
                    f"{sm['n']:,}", f"{sm['win_rate']*100:.1f}%", f"{sm['mean_net']:,.0f}",
                    f"{sm['median_net']:,.0f}", f"{sm['std_net']:,.0f}",
                    f"{sm['prob_loss']*100:.1f}%", f"{sm['var95']:,.0f}",
                    f"{sm['cvar95']:,.0f}", f"{sm['best5']:,.0f}",
                    f"{sm['mean_roi']*100:.1f}%", f"{sm['median_roi']*100:.1f}%",
                    f"{sm['prob_roi_over_100']*100:.1f}%",
                    f"{sm['median_annualised']*100:.1f}%", f"{sm['mean_duration']:.1f}",
                ],
            })
            st.dataframe(stats, hide_index=True, use_container_width=True)

        st.caption(
            "Model assumptions: the claim is won with the chosen probability. If won, the amount recovered is "
            "claim value times a random fraction whose average depends on defendant solvency (Low 50%, "
            "Medium 70%, High 90%). The investor's spend varies randomly around the requested funding (cost overruns), "
            "and duration varies around the estimate. The investor first recovers its spend, then takes the chosen "
            "share of what remains. Assumptions are illustrative, not calibrated on real data. "
            "VaR 95% is the 5th percentile of net profit; CVaR is the average of outcomes at or below it."
        )


def sensitivity_page(claims):
    theme.banner("Sensitivity Analysis", "How much does the LFRS move when a factor weight changes?")

    if not claims:
        st.info("No claims yet.")
    else:
        claim = ui.pick_claim(claims, "sens")

        result = re.score_claim(claim)

        factor_scores = result["factor_scores"]
        weights = {k: w for k, w in re.WEIGHTS.items() if k in factor_scores}

        if not weights:
            st.warning("Could not match factor names with model weights, so sensitivity cannot be computed.")
        else:
            def score_with(w):
                total_w = sum(w.values())
                return sum((w[k] / total_w) * float(factor_scores[k]) for k in w) * 10

            base_score = score_with(weights)

            shock = st.slider("Weight shock applied to one factor at a time (±%)", 10, 100, 50, step=10)

            rows = []
            for k in weights:
                up = dict(weights); up[k] = weights[k] * (1 + shock / 100)
                dn = dict(weights); dn[k] = weights[k] * (1 - shock / 100)
                rows.append({
                    "Factor": re.FACTOR_LABELS[k],
                    "Weight": round(weights[k], 3),
                    "Score (weight down)": round(score_with(dn), 2),
                    "Score (weight up)": round(score_with(up), 2),
                    "Max swing": round(abs(score_with(up) - score_with(dn)), 2),
                })
            sens_df = pd.DataFrame(rows).sort_values("Max swing", ascending=False)

            a, b, c = st.columns(3)
            with a:
                theme.pill("🎯", f"{base_score:.1f}", "Base LFRS (recomputed)")
            with b:
                theme.pill("📈", sens_df.iloc[0]["Factor"], "Most sensitive factor")
            with c:
                theme.pill("↔️", f"{sens_df['Max swing'].max():.2f}", "Largest swing (points)")

            with st.container(border=True):
                theme.panel_title("Score Change per Factor (tornado)")
                fig = go.Figure()
                ordered = sens_df.sort_values("Max swing")
                fig.add_trace(go.Bar(y=ordered["Factor"], x=ordered["Score (weight down)"] - base_score,
                                     orientation="h", name=f"Weight -{shock}%"))
                fig.add_trace(go.Bar(y=ordered["Factor"], x=ordered["Score (weight up)"] - base_score,
                                     orientation="h", name=f"Weight +{shock}%"))
                fig.update_layout(barmode="relative", height=380,
                                  xaxis_title="Change in LFRS (points)", yaxis_title="")
                st.plotly_chart(fig, use_container_width=True)

            with st.container(border=True):
                theme.panel_title("Sensitivity Table")
                st.dataframe(sens_df, hide_index=True, use_container_width=True)

            st.caption("Each factor weight is shocked on its own and all weights are re-normalised to sum to 1. "
                       "A small swing means the score is robust to expert-judgement weights.")

            with st.container(border=True):
                theme.panel_title("What if one factor changes?")
                x, y = st.columns([1.4, 1], gap="medium")
                with x:
                    f = st.selectbox("Factor", list(weights), format_func=lambda k: re.FACTOR_LABELS[k])
                    new = st.slider("New score of this factor (0-10)", 0, 10, int(factor_scores[f]),
                                    key=f"whatif_{claim['claim_id']}_{f}")
                changed = score_with(weights) + (new - factor_scores[f]) * weights[f] / sum(weights.values()) * 10
                with y:
                    theme.pill("🎯", f"{base_score:.1f} → {changed:.1f}",
                               f"{re.classify_lfrs(round(base_score, 1))} → {re.classify_lfrs(round(changed, 1))}")


def simulation_page():
    theme.banner("Case Simulation", "Synthetic Cases A, B, C: differentiation and consistency tests")
    st.caption("Demonstrates whether the framework can differentiate between strong, moderate and high-risk claims "
               "(Section 3.23). These cases are synthetic and are not market findings.")

    SYNTHETIC_CASES = {
        "Case A - Strong Claim": {
            "claim_type": "Contractual Dispute",
            "claim_value": 100_000_000, "funding_required": 15_000_000,
            "expected": "High suitability",
            "inputs": dict(legal_merits=8, evidence_strength="Strong", defendant_solvency="High",
                           probability_of_recovery=75, estimated_duration=24, claim_economics=8,
                           cost_risk=7, procedural_risk=7, regulatory_risk=6),
        },
        "Case B - Moderate Claim": {
            "claim_type": "Construction Dispute",
            "claim_value": 80_000_000, "funding_required": 20_000_000,
            "expected": "Conditional",
            "inputs": dict(legal_merits=6, evidence_strength="Moderate", defendant_solvency="Medium",
                           probability_of_recovery=50, estimated_duration=42, claim_economics=6,
                           cost_risk=5, procedural_risk=5, regulatory_risk=5),
        },
        "Case C - High-Risk Claim": {
            "claim_type": "Commercial Debt Claim",
            "claim_value": 120_000_000, "funding_required": 30_000_000,
            "expected": "Low suitability",
            "inputs": dict(legal_merits=3, evidence_strength="Weak", defendant_solvency="Low",
                           probability_of_recovery=25, estimated_duration=54, claim_economics=4,
                           cost_risk=3, procedural_risk=4, regulatory_risk=4),
        },
    }

    rows = []
    for name, case in SYNTHETIC_CASES.items():
        res = re.calculate_lfrs(**case["inputs"])
        er = fm.calculate_expected_recovery(case["claim_value"], case["inputs"]["probability_of_recovery"])
        costs = fm.estimate_costs(case["claim_value"], case["funding_required"])
        enr = fm.calculate_expected_net_recovery(er, costs)
        suitability = fm.calculate_funding_suitability(
            case["claim_value"], case["funding_required"], enr, res["lfrs_score"]
        )
        rows.append({
            "Case": name,
            "Claim Value (PKR)": case["claim_value"],
            "Funding Required (PKR)": case["funding_required"],
            "LFRS": res["lfrs_score"],
            "Model Classification": res["classification"],
            "Expected Net Recovery (PKR)": enr,
            "Model Suitability": suitability,
            "Report Expectation": case["expected"],
        })

    sim_df = pd.DataFrame(rows)
    with st.container(border=True):
        theme.panel_title("Results")
        st.dataframe(sim_df, use_container_width=True, hide_index=True)

    with st.container(border=True):
        theme.panel_title("LFRS by Synthetic Case")
        fig = px.bar(sim_df, x="Case", y="LFRS", color="Model Classification",
                     color_discrete_map={"Low Risk / High Suitability": theme.POSITIVE, "Moderate Risk": theme.BLUE,
                                         "Conditional": theme.AMBER, "High Risk": theme.NEGATIVE},
                     text="LFRS", range_y=[0, 100])
        fig.update_layout(height=340)
        st.plotly_chart(fig, use_container_width=True)

    scores = sim_df["LFRS"].tolist()
    if scores[0] > scores[1] > scores[2]:
        st.success("Differentiation test passed: LFRS ranks Case A > Case B > Case C.")
    else:
        st.error("Differentiation test failed: the scores do not rank the cases as expected.")

    with st.container(border=True):
        theme.panel_title("Consistency Test")
        st.caption("Runs every case 50 times. The same inputs should always give the same LFRS.")
        if st.button("Run Consistency Test"):
            all_consistent = True
            for name, case in SYNTHETIC_CASES.items():
                outputs = {re.calculate_lfrs(**case["inputs"])["lfrs_score"] for _ in range(50)}
                if len(outputs) != 1:
                    all_consistent = False
            if all_consistent:
                st.success("Consistency test passed: identical inputs gave identical scores in all 50 runs for every case.")
            else:
                st.error("Consistency test failed: scores varied between runs.")
