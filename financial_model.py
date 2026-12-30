"""
Financial Underwriting Model
Implements: Expected Recovery (ER), Expected Net Recovery (ENR),
and Scenario Analysis (Optimistic / Base / Pessimistic) as described
in the LitFund Pakistan research (Sections 2.11, 3.18, 3.19).
"""


def calculate_expected_recovery(claim_value: float, probability_of_recovery: float) -> float:
    """
    ER = Claim Value (CV) x Probability of Recovery (PR)
    probability_of_recovery is expected as a percentage (0-100).
    """
    pr_fraction = probability_of_recovery / 100
    return round(claim_value * pr_fraction, 2)


def calculate_expected_net_recovery(expected_recovery: float, estimated_costs: float) -> float:
    """
    ENR = Expected Recovery (ER) - Costs
    """
    return round(expected_recovery - estimated_costs, 2)


def estimate_costs(claim_value: float, funding_required: float) -> float:
    """
    Simple cost estimation model: legal/expert costs are typically a
    portion of the funding requirement. This can be refined once
    real stakeholder cost data is available.
    """
    return round(funding_required * 0.15, 2)  # assumes 15% overhead on funding


def scenario_analysis(claim_value: float, funding_required: float, probability: float = 50,
                      duration_months: float = 24, funder_share: float = 0.30):
    """
    Optimistic, Base and Pessimistic scenarios (Section 3.19), built around the claim's own
    recovery probability and duration:
      Optimistic  - the gap to certainty shrinks by 60%, 0.7 x duration
      Base        - the claim's own probability and duration
      Pessimistic - half the probability, 1.5 x duration
    For a 50% claim this gives 80 / 50 / 25%.
    """
    probability = min(max(float(probability), 0.0), 100.0)
    scenarios = {
        "Optimistic": (probability + (100 - probability) * 0.6, 0.7),
        "Base": (probability, 1.0),
        "Pessimistic": (probability * 0.5, 1.5),
    }

    results = {}
    costs = estimate_costs(claim_value, funding_required)

    for name, (pr, duration_multiplier) in scenarios.items():
        er = calculate_expected_recovery(claim_value, pr)
        split = waterfall(er, funding_required, funder_share)
        results[name] = {
            "probability_of_recovery": round(pr, 1),
            "duration_months": round(duration_months * duration_multiplier),
            "expected_recovery": er,
            "costs": costs,
            "expected_net_recovery": calculate_expected_net_recovery(er, costs),
            "funder_receives": split["funder"],
            "claimant_receives": split["claimant"],
        }

    return results


def waterfall(recovery: float, funding: float, funder_share: float = 0.30):
    """
    Payment order used on every page, and the same as in the Monte Carlo model: the funder's capital
    is repaid first, then the funder takes its share (a fraction) of what is left.
    """
    capital = min(recovery, funding)
    profit = funder_share * max(recovery - funding, 0.0)
    return {
        "capital_repaid": round(capital, 2),
        "funder_profit": round(profit, 2),
        "funder": round(capital + profit, 2),
        "claimant": round(recovery - capital - profit, 2),
        "funder_net": round(capital + profit - funding, 2),
    }


def assess_claim(claim, funder_share: float = 0.30):
    """All funding figures for one claim, so every page and the PDF show the same numbers."""
    scenarios = scenario_analysis(claim["claim_value"], claim["funding_required"],
                                  claim["probability_of_recovery"], claim["estimated_duration"], funder_share)
    base = scenarios["Base"]
    return {
        "scenarios": scenarios,
        "expected_recovery": base["expected_recovery"],
        "costs": base["costs"],
        "expected_net_recovery": base["expected_net_recovery"],
        "suitability": calculate_funding_suitability(
            claim["claim_value"], claim["funding_required"], base["expected_net_recovery"],
            claim["lfrs_score"] or 0),
    }


def calculate_funding_suitability(
    claim_value: float,
    funding_required: float,
    expected_net_recovery: float,
    lfrs_score: float,
) -> str:
    """
    Funding suitability logic (Section 3.18.1): a high LFRS alone does
    NOT guarantee suitability - the relationship between funding
    required and expected net recovery also matters.
    """
    if funding_required <= 0:
        return "Not Suitable"

    coverage_ratio = expected_net_recovery / funding_required

    if lfrs_score >= 80 and coverage_ratio >= 3:
        return "Highly Suitable"
    elif lfrs_score >= 65 and coverage_ratio >= 2:
        return "Suitable"
    elif lfrs_score >= 50 and coverage_ratio >= 1:
        return "Conditional - Further Due Diligence Required"
    else:
        return "Not Suitable at Initial Screening"


def calculate_return_scenarios(expected_recovery: float, funding_required: float):
    """
    Demonstrates alternative funding-return structures mentioned in
    Section 2.12 (Return Modelling): recovery percentage, capital
    plus fixed return, and negotiated return.
    """
    recovery_share_pct = 30  # illustrative - subject to legal/regulatory validation
    fixed_multiple = 2.0     # illustrative - capital x multiple

    return {
        "Recovery Percentage Model": round(expected_recovery * (recovery_share_pct / 100), 2),
        "Capital Plus Fixed Return": round(funding_required * fixed_multiple, 2),
        "Negotiated Return (illustrative 25%)": round(expected_recovery * 0.25, 2),
    }
