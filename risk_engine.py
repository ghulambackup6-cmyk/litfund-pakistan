"""
LFRS - Litigation Finance Risk Score Engine
Implements the weighted risk-scoring model described in the research:
Legal Merits 25%, Evidence 15%, Recovery/Defendant 15%, Claim Economics 15%,
Duration 10%, Cost Risk 10%, Procedural Risk 5%, Regulatory/Conflict 5%
"""

DEFAULT_WEIGHTS = {
    "legal_merits": 0.25,
    "evidence": 0.15,
    "recovery_defendant": 0.15,
    "claim_economics": 0.15,
    "duration": 0.10,
    "cost_risk": 0.10,
    "procedural_risk": 0.05,
    "regulatory_risk": 0.05,
}

# Weights in use. The law firm can replace them with AHP weights; see set_weights().
WEIGHTS = dict(DEFAULT_WEIGHTS)


def set_weights(weights=None):
    """Use other factor weights (None = the default weights). They are scaled to add up to 1."""
    weights = weights or DEFAULT_WEIGHTS
    if set(weights) != set(DEFAULT_WEIGHTS) or min(weights.values()) < 0:
        raise ValueError("weights must cover the eight factors and cannot be negative")
    total = sum(weights.values())
    WEIGHTS.update({k: float(weights[k]) / total for k in DEFAULT_WEIGHTS})


FACTOR_LABELS = {
    "legal_merits": "Legal merits",
    "evidence": "Evidence quality",
    "recovery_defendant": "Defendant solvency / recovery prospects",
    "claim_economics": "Claim economics",
    "duration": "Estimated duration",
    "cost_risk": "Cost risk",
    "procedural_risk": "Procedural risk",
    "regulatory_risk": "Regulatory / conflict risk",
}

INPUT_FIELDS = ["legal_merits", "evidence_strength", "defendant_solvency", "probability_of_recovery",
                "estimated_duration", "claim_economics", "cost_risk", "procedural_risk", "regulatory_risk"]

TEXT_TO_SCORE = {
    "Weak": 3, "Low": 3,
    "Moderate": 6, "Medium": 6,
    "Strong": 9, "High": 9,
}


def normalize_evidence(evidence_strength: str) -> int:
    return TEXT_TO_SCORE.get(evidence_strength, 5)


def normalize_solvency(defendant_solvency: str) -> int:
    return TEXT_TO_SCORE.get(defendant_solvency, 5)


def normalize_duration(months: int) -> int:
    if months <= 12:
        return 9
    elif months <= 24:
        return 7
    elif months <= 36:
        return 5
    elif months <= 48:
        return 3
    else:
        return 1


def calculate_lfrs(
    legal_merits: int,
    evidence_strength: str,
    defendant_solvency: str,
    probability_of_recovery: int,
    estimated_duration: int,
    claim_economics: int = 5,
    cost_risk: int = 5,
    procedural_risk: int = 5,
    regulatory_risk: int = 5,
):
    evidence_score = normalize_evidence(evidence_strength)
    solvency_score = normalize_solvency(defendant_solvency)
    duration_score = normalize_duration(estimated_duration)
    recovery_prob_score = round(probability_of_recovery / 10)

    recovery_defendant_score = round((solvency_score + recovery_prob_score) / 2)

    factor_scores = {
        "legal_merits": legal_merits,
        "evidence": evidence_score,
        "recovery_defendant": recovery_defendant_score,
        "claim_economics": claim_economics,
        "duration": duration_score,
        "cost_risk": cost_risk,
        "procedural_risk": procedural_risk,
        "regulatory_risk": regulatory_risk,
    }

    weighted_sum = sum(
        factor_scores[factor] * WEIGHTS[factor] for factor in WEIGHTS
    )

    lfrs_score = round(weighted_sum * 10, 1)

    classification = classify_lfrs(lfrs_score)
    explanation = generate_explanation(factor_scores)

    return {
        "lfrs_score": lfrs_score,
        "classification": classification,
        "factor_scores": factor_scores,
        "explanation": explanation,
    }


def score_claim(claim):
    """LFRS result for a saved claim or any dict that holds the nine inputs."""
    return calculate_lfrs(**{k: claim[k] for k in INPUT_FIELDS})


def classify_lfrs(score: float) -> str:
    if score >= 80:
        return "Low Risk / High Suitability"
    elif score >= 65:
        return "Moderate Risk"
    elif score >= 50:
        return "Conditional"
    else:
        return "High Risk"


def generate_explanation(factor_scores: dict):
    positive_factors = []
    negative_factors = []

    for factor, score in factor_scores.items():
        label = FACTOR_LABELS[factor]
        if score >= 7:
            positive_factors.append(f"{label} (score: {score}/10)")
        elif score <= 4:
            negative_factors.append(f"{label} (score: {score}/10)")

    return {
        "positive_factors": positive_factors,
        "negative_factors": negative_factors,
    }
