"""
Report Generator
Produces a downloadable preliminary underwriting report (PDF) for a claim.
The report is a decision-support document, not legal or investment advice.
"""

from datetime import datetime
from fpdf import FPDF

import access
import config as cfg
import database as db
import document_analyzer as da
import financial_model as fm
import risk_engine as risk

FACTOR_LABELS = risk.FACTOR_LABELS


def _clean(text) -> str:
    """fpdf's built-in fonts only support Latin-1, so replace anything else."""
    return str(text).encode("latin-1", "replace").decode("latin-1")


class ReportPDF(FPDF):
    def header(self):
        self.set_font("Helvetica", "B", 14)
        self.cell(0, 10, "LitFund Pakistan - Preliminary Underwriting Report",
                  new_x="LMARGIN", new_y="NEXT", align="C")
        self.ln(2)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")


def _section(pdf, title):
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_fill_color(230, 230, 230)
    pdf.cell(0, 8, _clean(title), new_x="LMARGIN", new_y="NEXT", fill=True)
    pdf.set_font("Helvetica", "", 10)


def _line(pdf, label, value):
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(60, 7, _clean(label))
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 7, _clean(value), new_x="LMARGIN", new_y="NEXT")


def generate_claim_report(claim: dict) -> bytes:
    result = risk.score_claim(claim)
    money = fm.assess_claim(claim)
    scenarios = money["scenarios"]
    expected_recovery, costs = money["expected_recovery"], money["costs"]
    net_recovery, suitability = money["expected_net_recovery"], money["suitability"]
    ratings = db.get_ratings(claim["claim_id"])

    pdf = ReportPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "", 10)

    _line(pdf, "Claim ID:", claim["claim_id"])
    _line(pdf, "Generated:", datetime.now().strftime("%d %b %Y, %H:%M"))
    _line(pdf, "Status:", claim["status"])

    _section(pdf, "1. Claim Summary")
    if claim.get("redacted"):
        pdf.cell(0, 7, "Names are hidden in this investor version.", new_x="LMARGIN", new_y="NEXT")
    _line(pdf, "Claimant:", claim["claimant_name"])
    _line(pdf, "Defendant:", claim["defendant_name"])
    _line(pdf, "Claimant's KYC:", access.kyc_public_view(claim)["status"])
    _line(pdf, "Claim type:", claim["claim_type"])
    _line(pdf, "Claim value:", f"PKR {claim['claim_value']:,.0f}")
    _line(pdf, "Funding required:", f"PKR {claim['funding_required']:,.0f}")
    _line(pdf, "Estimated duration:", f"{claim['estimated_duration']} months")

    _section(pdf, "2. Litigation Finance Risk Score (LFRS)")
    _line(pdf, "LFRS:", f"{result['lfrs_score']} / 100")
    _line(pdf, "Classification:", result["classification"])

    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(80, 7, "Factor", border=1)
    pdf.cell(30, 7, "Weight", border=1)
    pdf.cell(30, 7, "Score (0-10)", border=1)
    pdf.cell(40, 7, "Contribution", border=1, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for factor, weight in risk.WEIGHTS.items():
        score = result["factor_scores"][factor]
        pdf.cell(80, 7, _clean(FACTOR_LABELS[factor]), border=1)
        pdf.cell(30, 7, f"{weight * 100:.0f}%", border=1)
        pdf.cell(30, 7, str(score), border=1)
        pdf.cell(40, 7, f"{score * weight * 10:.1f}", border=1, new_x="LMARGIN", new_y="NEXT")

    _section(pdf, "3. Score Explanation")
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, "Positive factors:", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    positives = result["explanation"]["positive_factors"] or ["None identified"]
    for item in positives:
        pdf.multi_cell(0, 6, _clean("- " + item), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 7, "Negative factors:", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    negatives = result["explanation"]["negative_factors"] or ["None identified"]
    for item in negatives:
        pdf.multi_cell(0, 6, _clean("- " + item), new_x="LMARGIN", new_y="NEXT")

    _section(pdf, f"4. Expert Legal Assessment by {cfg.FIRM_NAME}")
    firm = ratings.get("firm")
    if firm is None:
        _line(pdf, "Status:", "Pending. The score above uses the claimant's own values.")
    else:
        _line(pdf, "Rated by:", firm["rated_by"])
        _line(pdf, "LFRS by the law firm:", f"{firm['lfrs_score']} / 100")
        for source, name in (("ai", "AI analysis"), ("seeker", "Claimant's values")):
            if source in ratings:
                match = da.compare_ratings(ratings[source]["factors"], firm["factors"])[1]
                _line(pdf, f"Match with {name}:", f"{match:.0f}%")
        if firm["public_note"]:
            pdf.multi_cell(0, 6, _clean("Note: " + firm["public_note"]), new_x="LMARGIN", new_y="NEXT")
        if firm["is_demo"]:
            pdf.multi_cell(0, 6, _clean(f"Sample data for demonstration. Not a real opinion of {cfg.FIRM_NAME}."),
                           new_x="LMARGIN", new_y="NEXT")
    if "ai" in ratings:
        pdf.multi_cell(0, 6, _clean(cfg.AI_NOTICE), new_x="LMARGIN", new_y="NEXT")

    _section(pdf, "5. Financial Assessment")
    _line(pdf, "Stated recovery probability:", f"{claim['probability_of_recovery']}%")
    _line(pdf, "Expected recovery:", f"PKR {expected_recovery:,.0f}")
    _line(pdf, "Estimated costs:", f"PKR {costs:,.0f}")
    _line(pdf, "Expected net recovery:", f"PKR {net_recovery:,.0f}")
    _line(pdf, "Funding suitability:", suitability)

    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(30, 7, "Scenario", border=1)
    pdf.cell(25, 7, "Probability", border=1)
    pdf.cell(25, 7, "Duration", border=1)
    pdf.cell(50, 7, "Expected recovery (PKR)", border=1)
    pdf.cell(55, 7, "Expected net recovery (PKR)", border=1, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    for name, s in scenarios.items():
        pdf.cell(30, 7, name, border=1)
        pdf.cell(25, 7, f"{s['probability_of_recovery']:.0f}%", border=1)
        pdf.cell(25, 7, f"{s['duration_months']} months", border=1)
        pdf.cell(50, 7, f"{s['expected_recovery']:,.0f}", border=1)
        pdf.cell(55, 7, f"{s['expected_net_recovery']:,.0f}", border=1, new_x="LMARGIN", new_y="NEXT")

    _section(pdf, "6. Important Notice")
    pdf.set_font("Helvetica", "I", 9)
    pdf.multi_cell(
        0, 5,
        _clean(
            "This report is a decision-support output from a research prototype. It does not "
            "predict the outcome of any case, is not legal or investment advice, and does not "
            "guarantee any return. The LFRS weights and thresholds are provisional design "
            "assumptions pending validation. Third-party litigation funding is legally unsettled "
            "in Pakistan; specialist legal advice is required before any commercial use."
        ),
        new_x="LMARGIN", new_y="NEXT",
    )

    return bytes(pdf.output())
