"""Streamlit page: derive LFRS weights from expert judgements with AHP."""
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ahp
import database as db
import theme
import ui
import workflow

LABELS = {
    "legal_merits": "Legal merits",
    "evidence": "Evidence strength",
    "recovery_defendant": "Recovery / defendant solvency",
    "claim_economics": "Claim economics",
    "duration": "Duration",
    "cost_risk": "Cost risk",
    "procedural_risk": "Procedural risk",
    "regulatory_risk": "Regulatory risk",
}

SAATY = [
    ("1", "Equally important"),
    ("3", "Moderately more important"),
    ("5", "Strongly more important"),
    ("7", "Very strongly more important"),
    ("9", "Extremely more important"),
    ("2, 4, 6, 8", "In-between values"),
]


def _label(k):
    return LABELS.get(k, k.replace("_", " ").title())


def _fmt(v):
    v = int(v)
    if v == 0:
        return "Equal"
    return f"Left {v + 1}x" if v > 0 else f"Right {-v + 1}x"


def render(user, current_weights):
    keys = list(current_weights.keys())
    n = len(keys)
    pairs = ahp.all_pairs(n)

    experts = db.get_ahp_experts()

    theme.banner("AHP Weights", "Derive the LFRS factor weights from expert judgement instead of assumption",
                 quote=False)

    tab_enter, tab_result, tab_guide = st.tabs(["1. Enter expert judgements", "2. Results", "3. Survey guide"])

    # ---------------- enter ----------------
    with tab_enter:
        with st.container(border=True):
            theme.panel_title("Add one expert")
            st.caption("For each pair, move the slider towards the factor the expert thinks matters more. "
                       "0 = equally important. Each step adds 1 to the 1-9 Saaty scale.")
            name = st.text_input("Expert name or code (e.g. Lawyer-1)", key="ahp_name")
            with st.expander(f"Pairwise comparisons ({len(pairs)} pairs)", expanded=True):
                vals = {}
                for (i, j) in pairs:
                    a, b = _label(keys[i]), _label(keys[j])
                    v = st.slider(f"{a}   vs   {b}", -8, 8, 0, key=f"ahp_{i}_{j}",
                                  help="Negative = right factor more important, positive = left factor more important")
                    st.caption(f"{_fmt(v)}  ·  left = {a}, right = {b}")
                    vals[(i, j)] = v
            if st.button("Add this expert"):
                if not name.strip():
                    st.error("Please enter an expert name or code first.")
                else:
                    ratios = {p: ahp.slider_to_ratio(v) for p, v in vals.items()}
                    A = ahp.build_matrix(n, ratios)
                    experts[name.strip()] = A.tolist()
                    db.save_ahp_expert(name.strip(), A.tolist())
                    db.audit(user, "AHP expert saved", detail=name.strip())
                    _, _, cr = ahp.consistency(A)
                    if cr > 0.10:
                        st.warning(f"Saved, but consistency ratio is {cr:.3f} (above 0.10). "
                                   "Ask the expert to revisit contradictory answers.")
                    else:
                        st.success(f"Saved. Consistency ratio {cr:.3f} (acceptable, below 0.10).")

        if experts:
            st.write("")
            with st.container(border=True):
                theme.panel_title("Experts added so far")
                rows = []
                for nm, M in experts.items():
                    A = np.array(M)
                    _, _, cr = ahp.consistency(A)
                    rows.append({"Expert": nm, "Consistency ratio": round(cr, 3),
                                 "Acceptable (< 0.10)": "Yes" if cr <= 0.10 else "No"})
                st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
                rm = st.selectbox("Remove an expert", ["(none)"] + list(experts.keys()))
                if rm != "(none)" and st.button("Remove"):
                    db.delete_ahp_expert(rm)
                    db.audit(user, "AHP expert removed", detail=rm)
                    st.rerun()

        with st.container(border=True):
            theme.panel_title("Save or load expert data")
            st.caption("Experts are saved in the database. The file is a backup, or a way to move them to another copy.")
            if experts:
                st.download_button("Download experts (JSON)",
                                   json.dumps({"factors": keys, "experts": experts}, indent=2),
                                   file_name="ahp_experts.json", mime="application/json")
            up = st.file_uploader("Load a saved experts file", type=["json"], key="ahp_upload")
            if up is not None and st.button("Load file"):
                try:
                    data = json.load(up)
                    if data.get("factors") != keys:
                        st.error("This file uses different factors from the current model.")
                    else:
                        for nm, M in data["experts"].items():
                            A = np.array(M, dtype=float)
                            if A.shape != (n, n) or not np.allclose(A * A.T, 1, atol=0.01) or (A <= 0).any():
                                raise ValueError(f"the answers of {nm} are not a valid AHP matrix")
                        for nm, M in data["experts"].items():
                            db.save_ahp_expert(str(nm), M)
                        st.success(f"Loaded {len(data['experts'])} expert(s).")
                        st.rerun()
                except Exception as e:
                    st.error(f"Could not read the file: {e}")

    # ---------------- results ----------------
    with tab_result:
        if not experts:
            st.info("Add at least one expert in the first tab to see the derived weights.")
        else:
            mats = [np.array(M) for M in experts.values()]
            G = ahp.aggregate(mats)
            w = ahp.weights(G)
            lam, ci, cr = ahp.consistency(G, w)

            c1, c2, c3 = st.columns(3)
            with c1:
                theme.pill("👥", len(experts), "Experts")
            with c2:
                theme.pill("🧮", f"{cr:.3f}", "Group consistency ratio")
            with c3:
                theme.pill("✅" if cr <= 0.10 else "⚠️", "Acceptable" if cr <= 0.10 else "Review answers",
                           "Rule: CR below 0.10")

            cur = np.array([float(current_weights[k]) for k in keys])
            cur = cur / cur.sum()
            df = pd.DataFrame({
                "Factor": [_label(k) for k in keys],
                "Current weight": cur,
                "AHP weight": w,
                "Change": w - cur,
            })

            with st.container(border=True):
                theme.panel_title("AHP weights vs current weights")
                f = go.Figure()
                f.add_trace(go.Bar(x=df["Factor"], y=df["Current weight"], name="Current",
                                   marker_color="#94A3B8"))
                f.add_trace(go.Bar(x=df["Factor"], y=df["AHP weight"], name="AHP (expert-derived)",
                                   marker_color=theme.CYAN))
                f.update_layout(barmode="group", height=340, yaxis_tickformat=".0%")
                st.plotly_chart(f, use_container_width=True)
                show = df.copy()
                for c in ["Current weight", "AHP weight", "Change"]:
                    show[c] = (show[c] * 100).round(1).astype(str) + "%"
                st.dataframe(show, hide_index=True, use_container_width=True)

            with st.container(border=True):
                theme.panel_title("Use these weights")
                st.write("Applying the weights changes the LFRS of every claim. You can go back at any time.")
                c1, c2 = st.columns(2)
                if c1.button("Apply AHP weights to the LFRS", disabled=cr > 0.10):
                    workflow.apply_weights(user, {k: float(x) for k, x in zip(keys, w)})
                    ui.flash("The AHP weights are in use and every claim was scored again.")
                    st.rerun()
                if c2.button("Restore the default weights"):
                    workflow.apply_weights(user, None)
                    ui.flash("The default weights are in use again.")
                    st.rerun()
                if cr > 0.10:
                    st.caption("The answers are not consistent enough (CR above 0.10), so they cannot be applied.")
                st.download_button("Download weights (CSV)", df.to_csv(index=False),
                                   file_name="ahp_weights.csv", mime="text/csv")
            if len(experts) < 5:
                st.warning("Fewer than 5 experts: treat this as a pilot. Aim for 5 to 10 for the report.")

    # ---------------- guide ----------------
    with tab_guide:
        with st.container(border=True):
            theme.panel_title("What AHP does, in one paragraph")
            st.write("Instead of choosing weights by assumption, experts compare the factors two at a time. "
                     "The method turns these comparisons into weights and checks that the answers do not "
                     "contradict each other (consistency ratio below 0.10).")
        with st.container(border=True):
            theme.panel_title("Scale to explain to the experts")
            st.table(pd.DataFrame(SAATY, columns=["Value", "Meaning"]))
        with st.container(border=True):
            theme.panel_title("Questions for your survey form")
            qs = [f"{k + 1}. Which matters more when judging a litigation funding claim: "
                  f"{_label(keys[i])} or {_label(keys[j])}? By how much (1 to 9)?"
                  for k, (i, j) in enumerate(pairs)]
            st.caption(f"{len(qs)} questions, one per pair. Ask 5 to 10 lawyers or funders.")
            text = "\n".join(qs)
            st.text_area("Copy into Google Forms", text, height=240)
            st.download_button("Download questions (TXT)", text, file_name="ahp_survey_questions.txt")
