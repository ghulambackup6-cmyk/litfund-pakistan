"""AI-assisted document analysis: spaCy named entities plus transparent keyword rules (report, Table 3.2).

Step 1  spaCy (en_core_web_sm) finds organisations, people, places and dates in the PDF text.
Step 2  Fixed rules turn the text into suggested values for the claim form.

This is natural-language processing plus rules. It is not a trained model for court cases and it does not
predict who will win. Every suggestion comes with the words that caused it, so a person can check it.
"""
import re
from functools import lru_cache

from pypdf import PdfReader

MAX_CHARS = 200_000


# ---------------- word lists for the rules in Table 3.2 ----------------
EVIDENCE = ["agreement", "contract", "invoice", "award", "affidavit", "receipt", "notice", "purchase order",
            "bank statement", "cheque", "delivery challan", "correspondence", "email", "witness",
            "inspection report", "ledger", "acknowledgement", "certificate"]
SUPPORTING = ["breach", "breached", "default", "defaulted", "admitted", "liable", "decreed", "acknowledged",
              "failed to pay", "wrongful", "unpaid", "in favour of the claimant", "in favour of the plaintiff"]
WEAKENING = ["dismissed", "time-barred", "time barred", "barred by limitation", "set aside", "disputed",
             "denied", "without merit", "no evidence", "not maintainable", "frivolous"]
INSOLVENCY = ["insolvent", "insolvency", "winding up", "winding-up", "liquidation", "liquidator", "bankrupt",
              "bankruptcy"]
SOLVENT = ["bank", "government", "authority", "corporation", "limited"]
PROCEDURE = ["stay", "appeal", "remand", "jurisdiction", "objection", "adjournment", "restraining order",
             "interim application", "review petition"]
REGULATORY = ["sanction", "secp", "sbp", "licence", "license", "penalty", "regulator", "tax authority", "fbr",
              "money laundering"]
DURATION = ["appeal", "high court", "supreme court", "arbitration", "award", "foreign", "lcia", "icc"]

CLAIM_TYPE_WORDS = {
    "Commercial Arbitration": ["arbitration", "arbitrator", "arbitral", "lcia", "icc"],
    "Construction Dispute": ["construction", "contractor", "building works", "site", "bill of quantities"],
    "Supply-Chain Dispute": ["supply", "supplier", "shipment", "delivery", "goods", "consignment"],
    "Commercial Debt Claim": ["loan", "debt", "outstanding balance", "repayment", "finance facility", "borrower"],
    "Shareholder Dispute": ["shareholder", "shareholding", "directors", "dividend", "oppression"],
    "Contractual Dispute": ["contract", "agreement", "breach", "termination"],
}
CRIMINAL_WORDS = ["first information report", "ppc", "pakistan penal code", "accused", "bail", "offence"]

CITIES = {
    "Karachi": "Sindh", "Hyderabad": "Sindh", "Sukkur": "Sindh", "Larkana": "Sindh",
    "Lahore": "Punjab", "Faisalabad": "Punjab", "Multan": "Punjab", "Rawalpindi": "Punjab", "Sialkot": "Punjab",
    "Gujranwala": "Punjab", "Peshawar": "Khyber Pakhtunkhwa", "Abbottabad": "Khyber Pakhtunkhwa",
    "Quetta": "Balochistan", "Gwadar": "Balochistan", "Islamabad": "Islamabad Capital Territory",
    "Gilgit": "Gilgit-Baltistan", "Muzaffarabad": "Azad Jammu & Kashmir",
}

MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December|"
          "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec")
UNITS = {"thousand": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "million": 1e6, "mn": 1e6, "m": 1e6,
         "crore": 1e7, "crores": 1e7, "billion": 1e9, "bn": 1e9}
_UNIT = "|".join(sorted(UNITS, key=len, reverse=True))
_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_WORDS.update({w: 20 + 10 * i for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split())})
_WORDS["hundred"] = 100
_NUM_WORD = "|".join(sorted(_WORDS, key=len, reverse=True))


# ---------------- reading ----------------
def extract_text_from_pdf(uploaded_file):
    reader = PdfReader(uploaded_file)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("The PDF is protected by a password.")
    return "\n".join(page.extract_text() or "" for page in reader.pages)


@lru_cache(maxsize=1)
def _nlp():
    """Load spaCy once. None means it is not installed; the rules still work without it."""
    try:
        import spacy
        return spacy.load("en_core_web_sm", disable=["lemmatizer", "attribute_ruler", "tagger", "parser"])
    except Exception:
        return None


def spacy_available():
    return _nlp() is not None


def extract_entities(text):
    out = {"ORG": [], "PERSON": [], "GPE": [], "DATE": []}
    nlp = _nlp()
    if nlp is None:
        return out
    for ent in nlp(text[:100_000]).ents:
        value = " ".join(ent.text.split()).strip(" .,;:")
        if ent.label_ in out and len(value) > 2 and value not in out[ent.label_]:
            out[ent.label_].append(value)
    return out


# ---------------- helpers ----------------
def _snippet(text, start, end, width=45):
    a, b = max(0, start - width), min(len(text), end + width)
    return ("…" if a else "") + " ".join(text[a:b].split()) + ("…" if b < len(text) else "")


def find_words(text, words):
    """{word: snippet of its first use}. Whole words only; a simple plural 's' is accepted."""
    found = {}
    for w in words:
        m = re.search(rf"\b{re.escape(w)}s?\b", text, flags=re.IGNORECASE)
        if m:
            found[w] = _snippet(text, *m.span())
    return found


def _words_to_number(phrase):
    total = current = 0
    for w in phrase.lower().replace("-", " ").split():
        if w == "and":
            continue
        n = _WORDS[w]
        current = max(current, 1) * 100 if n == 100 else current + n
    return total + current


def extract_monetary_amounts(text):
    """List of {text, value, snippet} for rupee amounts, largest first. Understands lakh, crore, million."""
    patterns = [
        rf"(?:PKR|Rs\.?|Rupees)\s*(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<u>{_UNIT})?\b",
        rf"(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<u>{_UNIT})?\s*(?:rupees|PKR)\b",
        rf"\b(?P<w>(?:{_NUM_WORD})(?:[\s-]+(?:and\s+)?(?:{_NUM_WORD}))*)\s+(?P<u>{_UNIT})\s+rupees\b",
        rf"\brupees\s+(?P<w>(?:{_NUM_WORD})(?:[\s-]+(?:and\s+)?(?:{_NUM_WORD}))*)\s+(?P<u>{_UNIT})\b",
    ]
    found, taken = [], []
    for p in patterns:
        for m in re.finditer(p, text, flags=re.IGNORECASE):
            if any(m.start() < b and a < m.end() for a, b in taken):
                continue
            g = m.groupdict()
            n = float(g["n"].replace(",", "")) if g.get("n") else _words_to_number(g["w"])
            value = n * UNITS.get((g.get("u") or "").lower(), 1)
            if value <= 0:
                continue
            taken.append(m.span())
            found.append({"text": " ".join(m.group(0).split()), "value": value,
                          "snippet": _snippet(text, *m.span())})
    unique = {}
    for f in found:
        unique.setdefault(f["value"], f)
    return sorted(unique.values(), key=lambda f: -f["value"])


def extract_dates(text):
    pattern = (r"\b(?:\d{1,2}[-/.]\d{1,2}[-/.]\d{4}"
               rf"|(?:{MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}"
               rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?(?:{MONTHS})\.?,?\s+\d{{4}})\b")
    return list(dict.fromkeys(" ".join(d.split()) for d in re.findall(pattern, text, flags=re.IGNORECASE)))


def extract_clauses(text):
    found = re.findall(r"\b(?:clause|article|section)\s+\d+(?:\.\d+)*(?:\([a-z0-9]+\))?", text, flags=re.IGNORECASE)
    return list(dict.fromkeys(" ".join(f.split()).capitalize() for f in found))[:15]


def _clean_party(name):
    name = re.sub(r"\(\s*(?:the\s+)?[\"“']?(?:claimant|plaintiff|petitioner|respondent|defendant).*$", "", name,
                  flags=re.IGNORECASE)
    name = " ".join(name.split()).strip(" .,:;-–…\"“”'")
    name = re.sub(r"^(?:M/s\.?|Messrs\.?|the)\s+", "", name, flags=re.IGNORECASE)
    return name if 3 <= len(name) <= 90 else None


def extract_parties(text, entities):
    """(claimant, defendant), each {value, snippet} or None."""
    def label(words):
        m = re.search(rf"^[ \t]*(?:the\s+)?(?:{words})(?:\s+name)?\s*[:\-–]\s*(.+)$", text,
                      flags=re.IGNORECASE | re.MULTILINE)
        value = _clean_party(m.group(1)) if m else None
        return {"value": value, "snippet": _snippet(text, *m.span(), width=0)} if value else None

    claimant = label("claimant|plaintiff|petitioner|applicant")
    defendant = label("defendant|respondent")

    if not (claimant and defendant):
        # "X ... Plaintiff  VERSUS  Y ... Defendant"   or   "X vs. Y"
        m = re.search(r"([^\n]{3,120}?)\s*(?:\n|\s)[ \t.…]*(?:\(?(?:the\s+)?(?:claimant|plaintiff|petitioner)\)?s?)?"
                      r"\s*\n?\s*\b(?:versus|vs\.?|v\.)\s*\n?\s*([^\n]{3,120})", text, flags=re.IGNORECASE)
        if m:
            a, b = (_clean_party(re.split(r"\.{2,}|…", g)[0]) for g in m.groups())
            snippet = _snippet(text, *m.span(), width=0)
            claimant = claimant or (a and {"value": a, "snippet": snippet})
            defendant = defendant or (b and {"value": b, "snippet": snippet})

    # spaCy fallback: organisations in the order they appear. This is only a guess and is labelled so.
    skip = re.compile(r"court|tribunal|act\b|secp|commission|judge|bench|ordinance", re.IGNORECASE)
    used = {p["value"].lower() for p in (claimant, defendant) if p}
    orgs = [o for o in entities["ORG"] if not skip.search(o) and o.lower() not in used]
    if not claimant and orgs:
        claimant = {"value": orgs.pop(0), "snippet": "Guess: first organisation named in the document"}
    if not defendant and orgs:
        defendant = {"value": orgs.pop(0), "snippet": "Guess: next organisation named in the document"}
    return claimant, defendant


# ---------------- Table 3.2 rules ----------------
def _quote(found, limit=3):
    return [f"“{w}”: {s}" for w, s in list(found.items())[:limit]]


def suggest_values(text, amounts=None):
    """Suggested form values. Each item: value, reason (rule in words), evidence (quotes)."""
    amounts = extract_monetary_amounts(text) if amounts is None else amounts
    out = {}

    ev = find_words(text, EVIDENCE)
    out["evidence_strength"] = {
        "value": "Weak" if len(ev) < 3 else "Moderate" if len(ev) <= 5 else "Strong",
        "reason": f"{len(ev)} kinds of evidence words found: {', '.join(ev) or 'none'}", "evidence": _quote(ev)}

    good, bad = find_words(text, SUPPORTING), find_words(text, WEAKENING)
    raw = 5 + min(len(good) * 1.0, 4) - min(len(bad) * 1.5, 4)
    merits = int(min(max(raw + 0.5, 1), 10))                   # rounds halves up
    out["legal_merits"] = {
        "value": merits,
        "reason": f"Starts at 5. Supporting words: {', '.join(good) or 'none'}. "
                  f"Weakening words: {', '.join(bad) or 'none'}",
        "evidence": _quote(good, 2) + _quote(bad, 2)}

    ins, solv = find_words(text, INSOLVENCY), find_words(text, SOLVENT)
    solvency = "Low" if ins else "High" if solv else "Medium"
    hits = ins or solv
    out["defendant_solvency"] = {
        "value": solvency,
        "reason": (f"Words found: {', '.join(hits)}" if hits else "No solvency or insolvency words found")
                  + ". The rule reads the whole document, so check that it refers to the defendant",
        "evidence": _quote(hits)}

    pr = find_words(text, PROCEDURE)
    out["procedural_risk"] = {"value": max(7 - len(pr), 1),
                              "reason": f"7 minus {len(pr)} procedure words: {', '.join(pr) or 'none'}",
                              "evidence": _quote(pr)}
    rg = find_words(text, REGULATORY)
    out["regulatory_risk"] = {"value": max(8 - len(rg), 1),
                              "reason": f"8 minus {len(rg)} regulatory words: {', '.join(rg) or 'none'}",
                              "evidence": _quote(rg)}
    du = find_words(text, DURATION)
    out["estimated_duration"] = {"value": 24 + 12 * min(len(du), 4),
                                 "reason": f"24 months plus 12 for each of (up to 4): {', '.join(du) or 'none'}",
                                 "evidence": _quote(du)}
    p = 20 + 5 * merits + {"Low": -10, "High": 10}.get(solvency, 0)
    out["probability_of_recovery"] = {"value": min(max(p, 5), 95),
                                      "reason": f"20 + 5 × legal merits ({merits}), adjusted for {solvency} solvency",
                                      "evidence": []}
    if amounts:
        out["claim_value"] = {"value": amounts[0]["value"], "reason": "Largest rupee amount in the document",
                              "evidence": [amounts[0]["snippet"]]}
    return out


def _suggest_details(text, entities):
    """Suggestions for the descriptive fields of the form."""
    out = {}
    claimant, defendant = extract_parties(text, entities)
    for key, party in (("claimant_name", claimant), ("defendant_name", defendant)):
        if party:
            out[key] = {"value": party["value"], "reason": "Party named in the document",
                        "evidence": [party["snippet"]]}

    scores = {t: find_words(text, words) for t, words in CLAIM_TYPE_WORDS.items()}
    best = max(scores, key=lambda t: len(scores[t]))
    if scores[best]:
        out["claim_type"] = {"value": best, "reason": f"Words found: {', '.join(scores[best])}",
                             "evidence": _quote(scores[best], 2)}

    crime = find_words(text, CRIMINAL_WORDS)
    if len(crime) >= 2:
        out["dispute_nature"] = {"value": "Criminal", "reason": f"Words found: {', '.join(crime)}",
                                 "evidence": _quote(crime, 2)}

    cities = {c: len(re.findall(rf"\b{c}\b", text, flags=re.IGNORECASE)) for c in CITIES}
    city = max(cities, key=cities.get)
    if cities[city]:
        m = re.search(rf"\b{city}\b", text, flags=re.IGNORECASE)
        reason = "Pakistani city named most often in the document"
        out["city"] = {"value": city, "reason": reason, "evidence": [_snippet(text, *m.span())]}
        out["province"] = {"value": CITIES[city], "reason": f"Province of {city}", "evidence": []}
    return out


def analyze_document(uploaded_file):
    """Read a PDF and return the facts found plus suggested form values."""
    return analyze_text(extract_text_from_pdf(uploaded_file)[:MAX_CHARS])


def analyze_text(text):
    if len(text.split()) < 20:
        raise ValueError("No readable text was found. The PDF may be a scanned image; please enter the values by hand.")
    entities = extract_entities(text)
    amounts = extract_monetary_amounts(text)
    sentences = lambda pattern: [_snippet(text, *m.span(), width=90)
                                 for m in list(re.finditer(pattern, text, flags=re.IGNORECASE))[:3]]
    return {
        "word_count": len(text.split()),
        "used_spacy": spacy_available(),
        "entities": entities,
        "amounts": amounts,
        "dates": extract_dates(text),
        "clauses": extract_clauses(text),
        "damages": sentences(r"\bdamages\b"),
        "counterclaims": sentences(r"\bcounter[- ]?claims?\b"),
        "suggestions": {**_suggest_details(text, entities), **suggest_values(text, amounts)},
    }


# ---------------- comparison with the law firm ----------------
FIELD_LABELS = {
    "legal_merits": "Legal merits", "evidence_strength": "Evidence strength",
    "defendant_solvency": "Defendant solvency", "probability_of_recovery": "Probability of recovery (%)",
    "estimated_duration": "Duration (months)", "claim_economics": "Claim economics", "cost_risk": "Cost risk",
    "procedural_risk": "Procedural risk", "regulatory_risk": "Regulatory risk",
}
_LEVEL = {"Weak": 0, "Low": 0, "Moderate": 1, "Medium": 1, "Strong": 2, "High": 2}
_RANGE = {"evidence_strength": 2, "defendant_solvency": 2, "probability_of_recovery": 100, "estimated_duration": 114}


def match_percent(field, a, b):
    """Match = 100 - |a - b| / range x 100. The range is 9 for scores from 1 to 10 (report, 3.35.11)."""
    a, b = _LEVEL.get(a, a), _LEVEL.get(b, b)
    return max(0.0, 100 - abs(float(a) - float(b)) / _RANGE.get(field, 9) * 100)


def compare_ratings(other, firm):
    """Rows for every factor rated by both sides, and the average match (None if nothing to compare)."""
    rows = []
    for field, label in FIELD_LABELS.items():
        if other.get(field) is not None and firm.get(field) is not None:
            rows.append({"field": field, "label": label, "other": other[field], "firm": firm[field],
                         "match": match_percent(field, other[field], firm[field])})
    return rows, (sum(r["match"] for r in rows) / len(rows) if rows else None)
