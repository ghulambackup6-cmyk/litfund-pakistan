"""One place for names, roles, statuses and wording used across LitFund Pakistan."""
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("LITFUND_DB", os.path.join(BASE_DIR, "data", "litfund.db"))
LEGACY_DB_PATH = os.environ.get("LITFUND_LEGACY_DB", os.path.join(BASE_DIR, "litfund.db"))
SEED_PATH = os.path.join(BASE_DIR, "seed_claims.json")

# ---------------- law firm ----------------
FIRM_NAME = "MAB Law Associate"

# ---------------- roles ----------------
ROLE_SEEKER = "Investment Seeker"
ROLE_INVESTOR = "Investor"
ROLE_FIRM = "Law Firm (Admin)"
SIGNUP_ROLES = [ROLE_SEEKER, ROLE_INVESTOR]          # the law firm account is never open for sign-up
LEGACY_ROLES = {"Claimant": ROLE_SEEKER, "Funder": ROLE_INVESTOR}

# ---------------- claims ----------------
CLAIM_TYPES = ["Contractual Dispute", "Commercial Arbitration", "Construction Dispute",
               "Supply-Chain Dispute", "Commercial Debt Claim", "Shareholder Dispute"]
DISPUTE_NATURES = ["Commercial", "Civil", "Criminal", "Other"]
CASE_STAGES = ["Not filed yet", "Legal notice sent", "Filed in court", "In arbitration",
               "Evidence stage", "Judgment awaited", "Under appeal"]
PROVINCES = ["Sindh", "Punjab", "Khyber Pakhtunkhwa", "Balochistan", "Islamabad Capital Territory",
             "Gilgit-Baltistan", "Azad Jammu & Kashmir", "Outside Pakistan"]
AMOUNT_PARTS = [("actual_claim", "Actual claim"), ("damages", "Damages"), ("legal_fees", "Legal fees"),
                ("other_expenses", "Other expenses"), ("compensation", "Compensation"),
                ("mental_distress", "Mental distress or other heads")]

ST_REVIEW, ST_CHANGES, ST_APPROVED = "Under Review", "Changes Requested", "Approved"
ST_FUNDED, ST_PROGRESS, ST_SETTLED, ST_REJECTED = "Funded", "In Progress", "Settled", "Rejected"
STATUSES = [ST_REVIEW, ST_CHANGES, ST_APPROVED, ST_FUNDED, ST_PROGRESS, ST_SETTLED, ST_REJECTED]
TIMELINE = [ST_REVIEW, ST_APPROVED, ST_FUNDED, ST_PROGRESS, ST_SETTLED]
INVESTOR_VISIBLE = [ST_APPROVED, ST_FUNDED, ST_PROGRESS, ST_SETTLED]
EDITABLE_BY_SEEKER = [ST_REVIEW, ST_CHANGES]

# ---------------- case file: stage name, share of funding released ----------------
MILESTONES = [("Claim filed", 20), ("Evidence submitted", 20), ("Hearing / trial", 30),
              ("Judgment", 20), ("Recovery / settlement", 10)]

# ---------------- documents ----------------
VIS_FIRM = "Law firm only"
VIS_SEEKER = "Investment seeker and law firm"
VIS_INVESTOR = "Also investors with full access"
VISIBILITIES = [VIS_FIRM, VIS_SEEKER, VIS_INVESTOR]
MAX_UPLOAD_MB = 10

# ---------------- KYC ----------------
KYC_NONE, KYC_PENDING, KYC_VERIFIED, KYC_REJECTED = "Not submitted", "Pending", "Verified", "Rejected"

# ---------------- financial defaults (same value on every page) ----------------
DEFAULT_FUNDER_SHARE = 30       # percent of proceeds left after the funder's capital is repaid

# ---------------- wording ----------------
AI_NOTICE = f"AI-generated assessment. It requires consultation with {FIRM_NAME}."
DISCLAIMER = ("Decision-support research prototype. It does not predict the outcome of any case and is not "
              "legal or investment advice.")
