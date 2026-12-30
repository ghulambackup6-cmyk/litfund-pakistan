"""Who may see and do what. Pages ask this module instead of deciding on their own."""
import config as cfg
import database as db

HIDDEN_CLAIMANT = "Hidden (claimant)"
HIDDEN_DEFENDANT = "Hidden (defendant)"
# Free text or details that could identify a party
_PRIVATE = ["owner", "summary", "city", "claimant_residence", "defendant_residence", "status_note",
            "amount_parts", "funded_by"]


def is_firm(user):
    return user["role"] == cfg.ROLE_FIRM


def is_investor(user):
    return user["role"] == cfg.ROLE_INVESTOR


def is_seeker(user):
    return user["role"] == cfg.ROLE_SEEKER


def has_full_access(user, claim):
    """Law firm: always. Seeker: own claims. Investor: only after the law firm grants access."""
    if is_firm(user):
        return True
    if is_seeker(user):
        return claim["owner"] == user["username"]
    row = db.get_interest(claim["claim_id"], user["username"])
    return bool(row and row["status"] == "Access granted") and claim["status"] in cfg.INVESTOR_VISIBLE


def redact(claim):
    c = dict(claim)
    c.update(claimant_name=HIDDEN_CLAIMANT, defendant_name=HIDDEN_DEFENDANT, redacted=True)
    for k in _PRIVATE:
        c[k] = None
    return c


def visible_claims(user):
    """The only way pages load claims: already filtered and redacted for this user."""
    claims = db.get_all_claims()
    if is_firm(user):
        return claims
    if is_seeker(user):
        return [c for c in claims if c["owner"] == user["username"]]
    granted = {i["claim_id"] for i in db.get_interests(user["username"]) if i["status"] == "Access granted"}
    out = []
    for c in claims:
        if c["status"] not in cfg.INVESTOR_VISIBLE or c["score_basis"] != "firm" or not c["owner"]:
            continue                        # only claims that the law firm assessed and approved
        if c["funded_by"] and c["funded_by"] != user["username"]:
            continue                        # already funded by somebody else
        out.append(c if c["claim_id"] in granted else redact(c))
    return out


def visible_documents(user, claim):
    docs = db.get_documents(claim_id=claim["claim_id"])
    if is_firm(user):
        return docs
    if not has_full_access(user, claim):
        return []
    allowed = {cfg.VIS_SEEKER, cfg.VIS_INVESTOR} if is_seeker(user) else {cfg.VIS_INVESTOR}
    return [d for d in docs if d["visibility"] in allowed]


def open_document(user, doc_id):
    """Return the document with its content, or None when this user may not open it."""
    doc = db.get_document(doc_id)
    if doc is None:
        return None
    if doc["kyc_username"]:
        return doc if is_firm(user) or doc["kyc_username"] == user["username"] else None
    claim = db.get_claim_by_id(doc["claim_id"])
    return doc if any(d["doc_id"] == doc_id for d in visible_documents(user, claim)) else None


def mask_id(number):
    n = str(number or "")
    return "•" * max(len(n) - 4, 0) + n[-4:]


def kyc_public_view(claim):
    """What an investor may know about a claimant's KYC: the result, never the identity."""
    owner = db.get_claim_by_id(claim["claim_id"])["owner"]      # a redacted claim no longer carries its owner
    k = db.get_kyc(owner)
    if not k:
        return {"status": cfg.KYC_NONE, "party_type": "-", "reviewed_at": None}
    return {"status": k["status"], "party_type": k["party_type"], "reviewed_at": k["reviewed_at"]}
