"""Actions that change data. Each one checks the role, applies the rule and writes the audit trail."""
import json

import access
import config as cfg
import database as db
import risk_engine as risk


class NotAllowed(Exception):
    """Raised with a message that can be shown to the user."""


def _firm_only(user):
    if not access.is_firm(user):
        raise NotAllowed(f"Only {cfg.FIRM_NAME} can do this.")


def _claim(claim_id):
    claim = db.get_claim_by_id(claim_id)
    if claim is None:
        raise NotAllowed("This claim no longer exists.")
    return claim


def factors_of(claim):
    return {k: claim[k] for k in db.FACTOR_FIELDS}


# ---------------- claim submission ----------------
def validate_claim(form):
    """List of problems in plain words (empty = fine)."""
    problems = []
    if not form["claimant_name"].strip():
        problems.append("Enter the claimant's name.")
    if not form["defendant_name"].strip():
        problems.append("Enter the defendant's name.")
    if form["claimant_name"].strip() and form["claimant_name"].strip().lower() == form["defendant_name"].strip().lower():
        problems.append("The claimant and the defendant cannot be the same.")
    if form["claim_value"] <= 0:
        problems.append("Enter a claim amount above zero.")
    if form["funding_required"] <= 0:
        problems.append("Enter the funding you need.")
    elif form["claim_value"] > 0 and form["funding_required"] >= form["claim_value"]:
        problems.append("The funding must be lower than the claim amount.")
    return problems


def submit_claim(user, form, ai=None, claim_id=None, is_demo=0):
    """Save a new claim, or save changes when claim_id is given. Returns (claim_id, LFRS result).

    ai: {"factors": {...}, "evidence": {...}} from the document analysis, or None.
    """
    if not access.is_seeker(user):
        raise NotAllowed("Only an Investment Seeker can submit a claim.")
    problems = validate_claim(form)
    if problems:
        raise NotAllowed(" ".join(problems))

    form = {**form, "claimant_name": form["claimant_name"].strip(), "defendant_name": form["defendant_name"].strip()}
    result = risk.score_claim(form)
    form.update(lfrs_score=result["lfrs_score"], lfrs_classification=result["classification"], score_basis="seeker")

    if claim_id is None:
        claim_id = db.insert_claim(form, owner=user["username"], is_demo=is_demo)
        db.audit(user, "Claim submitted", claim_id, f"LFRS {result['lfrs_score']}")
    else:
        claim = _claim(claim_id)
        if claim["owner"] != user["username"]:
            raise NotAllowed("You can only change your own claims.")
        if claim["status"] not in cfg.EDITABLE_BY_SEEKER:
            raise NotAllowed(f"A claim with status '{claim['status']}' can no longer be changed.")
        db.update_claim(claim_id, **form, status=cfg.ST_REVIEW, status_note=None)
        db.delete_rating(claim_id, "firm")          # the law firm must look at the new values
        db.audit(user, "Claim changed and resubmitted", claim_id, f"LFRS {result['lfrs_score']}")

    db.save_rating(claim_id, "seeker", factors_of(form), result["lfrs_score"], user["username"], is_demo=is_demo)
    if ai:
        # AI gives no value for claim economics and cost risk, so the AI has no LFRS of its own.
        db.save_rating(claim_id, "ai", ai["factors"], None, "Document analysis", evidence=ai["evidence"],
                       is_demo=is_demo)
    return claim_id, result


# ---------------- law firm: expert assessment and decisions ----------------
def save_firm_assessment(user, claim_id, factors, public_note="", private_note="", rated_by=None, is_demo=0):
    """The law firm's ratings become the official ratings of the claim."""
    _firm_only(user)
    claim = _claim(claim_id)
    if claim["status"] in (cfg.ST_FUNDED, cfg.ST_PROGRESS, cfg.ST_SETTLED) and claim["score_basis"] == "firm":
        raise NotAllowed("The assessment is locked because this claim is already funded.")
    result = risk.score_claim(factors)
    db.save_rating(claim_id, "firm", factors, result["lfrs_score"], rated_by or cfg.FIRM_NAME, public_note,
                   private_note, is_demo=is_demo)
    db.update_claim(claim_id, **factors, lfrs_score=result["lfrs_score"],
                    lfrs_classification=result["classification"], score_basis="firm")
    db.audit(user, "Expert assessment saved", claim_id, f"LFRS {result['lfrs_score']}")
    return result


TRANSITIONS = {
    cfg.ST_REVIEW: [cfg.ST_APPROVED, cfg.ST_CHANGES, cfg.ST_REJECTED],
    cfg.ST_CHANGES: [cfg.ST_REVIEW, cfg.ST_REJECTED],
    cfg.ST_APPROVED: [cfg.ST_REVIEW, cfg.ST_REJECTED],
    cfg.ST_REJECTED: [cfg.ST_REVIEW],
}


def approval_blockers(claim):
    """What is still missing before investors may see the claim."""
    missing = []
    kyc = db.get_kyc(claim["owner"])
    if not claim["owner"]:
        missing.append("The claim has no Investment Seeker account linked to it.")
    elif not kyc or kyc["status"] != cfg.KYC_VERIFIED:
        missing.append("The Investment Seeker's KYC is not verified.")
    if claim["score_basis"] != "firm":
        missing.append(f"The expert assessment by {cfg.FIRM_NAME} is not done.")
    if claim["dispute_nature"] == "Criminal":
        missing.append("Criminal matters cannot be offered for litigation funding.")
    if claim["funding_required"] >= claim["claim_value"]:
        missing.append("The funding is not lower than the claim amount.")
    return missing


def change_status(user, claim_id, status, note=""):
    _firm_only(user)
    claim = _claim(claim_id)
    if status not in TRANSITIONS.get(claim["status"], []):
        raise NotAllowed(f"A claim cannot go from '{claim['status']}' to '{status}'.")
    if status == cfg.ST_APPROVED and approval_blockers(claim):
        raise NotAllowed(" ".join(approval_blockers(claim)))
    if status in (cfg.ST_CHANGES, cfg.ST_REJECTED) and not note.strip():
        raise NotAllowed("Write a short reason, so the Investment Seeker knows what to do.")
    db.update_claim(claim_id, status=status, status_note=note.strip() or None)
    db.audit(user, f"Status: {claim['status']} to {status}", claim_id, note.strip())


def assign_owner(user, claim_id, username):
    _firm_only(user)
    owner = db.get_user(username)
    if not owner or owner["role"] != cfg.ROLE_SEEKER:
        raise NotAllowed("Choose an Investment Seeker account.")
    db.update_claim(claim_id, owner=username)
    db.audit(user, "Claim linked to account", claim_id, username)


# ---------------- KYC ----------------
def review_kyc(user, username, approve, note=""):
    _firm_only(user)
    if not approve and not note.strip():
        raise NotAllowed("Write a reason for the rejection.")
    db.review_kyc(username, cfg.KYC_VERIFIED if approve else cfg.KYC_REJECTED, note.strip(), user["username"])
    db.audit(user, "KYC verified" if approve else "KYC rejected", detail=username)


# ---------------- investors ----------------
def show_interest(user, claim_id, amount, message=""):
    if not access.is_investor(user):
        raise NotAllowed("Only an Investor can do this.")
    claim = next((c for c in access.visible_claims(user) if c["claim_id"] == claim_id), None)
    if claim is None or claim["status"] != cfg.ST_APPROVED:
        raise NotAllowed("This claim is not open for investment.")
    if not 0 < amount <= claim["funding_required"]:
        raise NotAllowed("The amount must be above zero and not more than the funding required.")
    old = db.get_interest(claim_id, user["username"])
    if old and old["status"] != "Declined":
        raise NotAllowed("You have already shown interest in this claim.")
    db.save_interest(claim_id, user["username"], amount, message.strip())
    db.audit(user, "Investor interest", claim_id, f"PKR {amount:,.0f}")


def decide_interest(user, claim_id, username, grant, note=""):
    _firm_only(user)
    db.decide_interest(claim_id, username, "Access granted" if grant else "Declined", note.strip())
    db.audit(user, "Full access granted" if grant else "Investor request declined", claim_id, username)


def fund_claim(user, claim_id, username):
    """Record who funds the claim. No money moves in this system."""
    _firm_only(user)
    claim, interest = _claim(claim_id), db.get_interest(claim_id, username)
    if claim["status"] != cfg.ST_APPROVED:
        raise NotAllowed("Only an approved claim can be marked as funded.")
    if not interest or interest["status"] != "Access granted":
        raise NotAllowed("Give this investor full access first.")
    db.update_claim(claim_id, status=cfg.ST_FUNDED, funded_by=username, funded_amount=interest["amount"])
    db.audit(user, "Claim marked as funded", claim_id, f"{username}, PKR {interest['amount']:,.0f}")


def complete_milestone(user, claim_id, step):
    """Steps are numbered from 0 and must be completed in order. Each one releases its share of the funding."""
    _firm_only(user)
    claim, done = _claim(claim_id), db.get_milestones(claim_id)
    if claim["status"] not in (cfg.ST_FUNDED, cfg.ST_PROGRESS):
        raise NotAllowed("Milestones start after the claim is funded.")
    if step != len(done) or step >= len(cfg.MILESTONES):
        raise NotAllowed("Complete the stages in order.")
    name, pct = cfg.MILESTONES[step]
    total = claim["funded_amount"] or claim["funding_required"]
    db.complete_milestone(claim_id, step, total * pct / 100, user["username"])
    db.audit(user, f"Milestone complete: {name}", claim_id, f"{pct}% released, PKR {total * pct / 100:,.0f}")
    last = step == len(cfg.MILESTONES) - 1
    db.update_claim(claim_id, status=cfg.ST_SETTLED if last else cfg.ST_PROGRESS)


# ---------------- documents ----------------
_SIGNATURES = {"application/pdf": b"%PDF", "image/png": b"\x89PNG", "image/jpeg": b"\xff\xd8\xff"}


def add_document(user, title, filename, content, claim_id=None, kyc=False, visibility=None):
    """Store a PDF, PNG or JPG. The type is read from the file itself, not from its name."""
    mime = next((m for m, sig in _SIGNATURES.items() if content.startswith(sig)), None)
    if mime is None:
        raise NotAllowed("Only PDF, PNG and JPG files are accepted.")
    if len(content) > cfg.MAX_UPLOAD_MB * 1024 * 1024:
        raise NotAllowed(f"The file is larger than {cfg.MAX_UPLOAD_MB} MB.")
    if kyc:
        return db.insert_document(title, filename, mime, content, cfg.VIS_SEEKER, user["username"],
                                  kyc_username=user["username"])
    claim = _claim(claim_id)
    if access.is_investor(user) or not access.has_full_access(user, claim):
        raise NotAllowed("You cannot add documents to this claim.")
    if not access.is_firm(user):
        visibility = cfg.VIS_SEEKER                     # only the law firm shares documents with investors
    doc_id = db.insert_document(title, filename, mime, content, visibility or cfg.VIS_SEEKER, user["username"],
                                claim_id=claim_id)
    db.audit(user, "Document uploaded", claim_id, title)
    return doc_id


def share_document(user, doc_id, visibility):
    _firm_only(user)
    doc = db.get_document(doc_id)
    db.set_document_visibility(doc_id, visibility)
    db.audit(user, "Document access changed", doc["claim_id"], f"{doc['title']}: {visibility}")


# ---------------- LFRS weights ----------------
def load_weights():
    """Use the weights saved in the database (called on every page load)."""
    saved = db.get_setting("weights")
    risk.set_weights(json.loads(saved) if saved else None)


def apply_weights(user, weights=None):
    """Use new factor weights (None = default) and score every claim again."""
    _firm_only(user)
    risk.set_weights(weights)
    if weights:
        db.set_setting("weights", json.dumps(dict(risk.WEIGHTS)))
    else:
        db.delete_setting("weights")
    for claim in db.get_all_claims():
        r = risk.score_claim(claim)
        db.update_claim(claim["claim_id"], lfrs_score=r["lfrs_score"], lfrs_classification=r["classification"])
    for claim_id, ratings in db.get_ratings().items():
        for source in ("seeker", "firm"):
            if source in ratings:
                x = ratings[source]
                db.save_rating(claim_id, source, x["factors"], risk.score_claim(x["factors"])["lfrs_score"],
                               x["rated_by"], x["public_note"], x["private_note"], x["evidence"], x["is_demo"])
    db.audit(user, "LFRS weights changed", detail="AHP weights applied" if weights else "Default weights restored")
