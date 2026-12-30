"""Capital-market calculations: share-price effect of a case result, and claims compared with a benchmark."""
import numpy as np


def share_price_impact(side, price, shares, claim_value, win_probability, funder_share=0.30):
    """Report, section 3.35.11. The market already priced the expected result, so only the surprise moves the price.

    side: "claimant" or "defendant" (which side the listed company is on).
    win_probability: chance that the CLAIM succeeds (0 to 1).
    Listed claimant : +(1 - p) x A / N if the claim succeeds, -p x A / N if it fails, A = claim less funder's share.
    Listed defendant: the signs are reversed and A is the full claim.
    """
    if price <= 0 or shares <= 0:
        raise ValueError("price and shares must be above zero")
    p = min(max(win_probability, 0.0), 1.0)
    amount = claim_value * (1 - funder_share) if side == "claimant" else claim_value
    sign = 1 if side == "claimant" else -1
    out = {"amount_at_stake": amount}
    for name, change in (("succeeds", sign * (1 - p) * amount / shares), ("fails", -sign * p * amount / shares)):
        new = max(price + change, 0.0)              # a share price cannot fall below zero
        out[name] = {"change": new - price, "price": new, "percent": (new / price - 1) * 100}
    return out


def price_paths(price, impact, volatility=0.30, days=90, decision_day=60, runs=25, seed=42):
    """Illustrative daily prices that jump on the judgment day. Returns (days, paths if won, paths if lost)."""
    rng = np.random.default_rng(seed)
    step = volatility / np.sqrt(252)
    walk = np.exp(np.cumsum(rng.normal(-0.5 * step ** 2, step, (runs, days)), axis=1))
    walk = np.hstack([np.ones((runs, 1)), walk]) * price
    t = np.arange(days + 1)
    after = (t >= decision_day).astype(float)
    return t, *(np.maximum(walk * (1 + after * impact[k]["percent"] / 100), 0) for k in ("succeeds", "fails"))


def asset_view(summary, net, funding, duration_months, risk_free=0.0):
    """Yearly return, yearly risk and Sharpe ratio of one claim, on the capital invested.

    The total ROI is turned into a yearly figure with simple (not compound) scaling, because one case pays
    once at the end. Risk is scaled with the square root of time.
    """
    years = max(duration_months / 12, 0.25)
    roi = net / funding
    yearly, vol = roi.mean() / years, roi.std() / np.sqrt(years)
    return {"return": yearly * 100, "risk": vol * 100, "prob_loss": summary["prob_loss"] * 100,
            "sharpe": (yearly * 100 - risk_free) / (vol * 100) if vol > 0 else 0.0}
