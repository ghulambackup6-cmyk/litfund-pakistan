"""SQLite storage for LitFund Pakistan. Every SQL statement of the app lives here."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime

import config as cfg

FACTOR_FIELDS = ["legal_merits", "evidence_strength", "defendant_solvency", "probability_of_recovery",
                 "estimated_duration", "claim_economics", "cost_risk", "procedural_risk", "regulatory_risk"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, full_name TEXT NOT NULL, role TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1, failed_logins INTEGER NOT NULL DEFAULT 0, locked_until TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0, created_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_law_firm ON users(role) WHERE role = 'Law Firm (Admin)';

CREATE TABLE IF NOT EXISTS claims (
    claim_id TEXT PRIMARY KEY, owner TEXT REFERENCES users(username),
    claimant_name TEXT NOT NULL, defendant_name TEXT NOT NULL,
    claimant_residence TEXT, defendant_residence TEXT, dispute_nature TEXT DEFAULT 'Commercial',
    country TEXT DEFAULT 'Pakistan', province TEXT, city TEXT, case_stage TEXT, summary TEXT,
    claim_type TEXT NOT NULL, claim_value REAL NOT NULL, amount_parts TEXT, funding_required REAL NOT NULL,
    legal_merits INTEGER, evidence_strength TEXT, defendant_solvency TEXT, estimated_duration INTEGER,
    probability_of_recovery INTEGER, claim_economics INTEGER, cost_risk INTEGER, procedural_risk INTEGER,
    regulatory_risk INTEGER, lfrs_score REAL, lfrs_classification TEXT, score_basis TEXT DEFAULT 'seeker',
    status TEXT DEFAULT 'Under Review', status_note TEXT, funded_by TEXT, funded_amount REAL,
    is_demo INTEGER NOT NULL DEFAULT 0, created_at TEXT, updated_at TEXT);

CREATE TABLE IF NOT EXISTS ratings (
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    source TEXT NOT NULL CHECK (source IN ('ai','seeker','firm')),
    factors TEXT NOT NULL, lfrs_score REAL, public_note TEXT, private_note TEXT, evidence TEXT,
    rated_by TEXT, is_demo INTEGER NOT NULL DEFAULT 0, created_at TEXT, PRIMARY KEY (claim_id, source));

CREATE TABLE IF NOT EXISTS kyc (
    username TEXT PRIMARY KEY REFERENCES users(username) ON DELETE CASCADE,
    party_type TEXT, legal_name TEXT, id_number TEXT, phone TEXT, address TEXT, city TEXT,
    source_of_funds TEXT, is_pep INTEGER DEFAULT 0, status TEXT, review_note TEXT, reviewed_by TEXT,
    submitted_at TEXT, reviewed_at TEXT);

CREATE TABLE IF NOT EXISTS documents (
    doc_id INTEGER PRIMARY KEY AUTOINCREMENT, claim_id TEXT REFERENCES claims(claim_id) ON DELETE CASCADE,
    kyc_username TEXT REFERENCES users(username) ON DELETE CASCADE, title TEXT, filename TEXT, mime TEXT,
    size INTEGER, content BLOB, visibility TEXT, uploaded_by TEXT, uploaded_at TEXT);

CREATE TABLE IF NOT EXISTS milestones (
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE, step INTEGER NOT NULL,
    released REAL, completed_by TEXT, completed_at TEXT, PRIMARY KEY (claim_id, step));

CREATE TABLE IF NOT EXISTS funders (
    funder_id TEXT PRIMARY KEY, username TEXT UNIQUE REFERENCES users(username) ON DELETE CASCADE,
    funder_name TEXT NOT NULL, max_investment REAL NOT NULL, risk_appetite TEXT NOT NULL,
    preferred_claim_type TEXT, investment_horizon_months INTEGER, created_at TEXT);

CREATE TABLE IF NOT EXISTS matches (
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    funder_id TEXT NOT NULL REFERENCES funders(funder_id) ON DELETE CASCADE,
    match_score REAL NOT NULL, breakdown TEXT, created_at TEXT, PRIMARY KEY (claim_id, funder_id));

CREATE TABLE IF NOT EXISTS interests (
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
    amount REAL, message TEXT, status TEXT NOT NULL DEFAULT 'Pending', firm_note TEXT,
    created_at TEXT, decided_at TEXT, PRIMARY KEY (claim_id, username));

CREATE TABLE IF NOT EXISTS ahp_experts (name TEXT PRIMARY KEY, matrix TEXT NOT NULL, created_at TEXT);
CREATE TABLE IF NOT EXISTS reg_checks (
    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE, item TEXT NOT NULL,
    checked_by TEXT, checked_at TEXT, PRIMARY KEY (claim_id, item));
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, username TEXT, role TEXT, action TEXT NOT NULL,
    claim_id TEXT, detail TEXT);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
    BEGIN SELECT RAISE(ABORT, 'audit log entries cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
    BEGIN SELECT RAISE(ABORT, 'audit log entries cannot be deleted'); END;
"""


def now():
    return datetime.now().isoformat(timespec="seconds")


@contextmanager
def connect():
    """One transaction: commit on success, roll back on error, always close."""
    os.makedirs(os.path.dirname(cfg.DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(cfg.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _all(sql, args=()):
    with connect() as c:
        return [dict(r) for r in c.execute(sql, args)]


def _one(sql, args=()):
    rows = _all(sql, args)
    return rows[0] if rows else None


def _run(sql, args=()):
    with connect() as c:
        return c.execute(sql, args).rowcount


# ---------------- setup and import of the first version's data ----------------
def initialize_database():
    with connect() as c:
        c.executescript(SCHEMA)
    if get_setting("imported") is None:
        _import_first_version()
        set_setting("imported", now())


def _import_first_version():
    """Keep the claims of the first version.

    If the old litfund.db is still next to the app, its claims, funders and accounts are read from it.
    Otherwise the claims come from seed_claims.json (which holds no accounts).
    The old Admin and Lawyer accounts are not imported: the law firm is now the only administrator.
    """
    data = None
    if os.path.exists(cfg.LEGACY_DB_PATH):
        try:
            old = sqlite3.connect(f"file:{cfg.LEGACY_DB_PATH}?mode=ro", uri=True)
            old.row_factory = sqlite3.Row
            data = {t: [dict(r) for r in old.execute(f"SELECT * FROM {t}")]
                    for t in ("users", "claims", "funders")}
            old.close()
        except sqlite3.Error:
            data = None
    if data is None and os.path.exists(cfg.SEED_PATH):
        with open(cfg.SEED_PATH, encoding="utf-8") as f:
            data = json.load(f)
    if not data:
        return

    with connect() as c:
        for u in data.get("users", []):
            role = cfg.LEGACY_ROLES.get(u["role"])
            if role:
                name = u["username"].strip()
                if c.execute("SELECT 1 FROM users WHERE username = ?", (name,)).fetchone():
                    name = f"{name}-{'seeker' if role == cfg.ROLE_SEEKER else 'investor'}"
                c.execute("INSERT OR IGNORE INTO users (username, password_hash, full_name, role, created_at) "
                          "VALUES (?,?,?,?,?)",
                          (name, u["password_hash"], u["full_name"], role, u["created_at"]))
        cols = ["claim_id", "claimant_name", "defendant_name", "claim_type", "claim_value", "funding_required",
                *FACTOR_FIELDS, "lfrs_score", "lfrs_classification", "status", "created_at"]
        for r in data.get("claims", []):
            c.execute(f"INSERT OR IGNORE INTO claims ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                      [r.get(k) for k in cols])
            c.execute("INSERT OR IGNORE INTO ratings (claim_id, source, factors, lfrs_score, rated_by, created_at) "
                      "VALUES (?,?,?,?,?,?)",
                      (r["claim_id"], "seeker", json.dumps({k: r.get(k) for k in FACTOR_FIELDS}),
                       r.get("lfrs_score"), "first version", r.get("created_at")))
        for f in data.get("funders", []):
            if str(f["funder_name"]).strip() and (f["max_investment"] or 0) > 0:
                c.execute("INSERT OR IGNORE INTO funders (funder_id, funder_name, max_investment, risk_appetite, "
                          "preferred_claim_type, investment_horizon_months, created_at) VALUES (?,?,?,?,?,?,?)",
                          (f["funder_id"], f["funder_name"], f["max_investment"], f["risk_appetite"],
                           f["preferred_claim_type"], f["investment_horizon_months"], f["created_at"]))


def _next_id(c, table, column, prefix):
    """Next free number. The highest number ever used is remembered, so an ID is never given twice."""
    top = c.execute(f"SELECT MAX(CAST(SUBSTR({column}, {len(prefix) + 1}) AS INTEGER)) FROM {table}").fetchone()[0]
    row = c.execute("SELECT value FROM settings WHERE key = ?", (f"last_{table}",)).fetchone()
    n = max(top or 0, int(row[0]) if row else 0) + 1
    c.execute("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
              (f"last_{table}", str(n)))
    return f"{prefix}{n:03d}"


# ---------------- settings ----------------
def get_setting(key, default=None):
    row = _one("SELECT value FROM settings WHERE key = ?", (key,))
    return row["value"] if row else default


def set_setting(key, value):
    _run("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def delete_setting(key):
    _run("DELETE FROM settings WHERE key = ?", (key,))


# ---------------- users ----------------
def insert_user(username, password_hash, full_name, role, is_demo=0):
    try:
        _run("INSERT INTO users (username, password_hash, full_name, role, is_demo, created_at) VALUES (?,?,?,?,?,?)",
             (username, password_hash, full_name, role, is_demo, now()))
        return True
    except sqlite3.IntegrityError:
        return False


def get_user(username):
    return _one("SELECT * FROM users WHERE username = ?", (username,))


def get_users():
    return _all("SELECT username, full_name, role, active, is_demo, created_at FROM users ORDER BY created_at")


def get_firm_user():
    return _one("SELECT * FROM users WHERE role = ?", (cfg.ROLE_FIRM,))


def update_user(username, **fields):
    allowed = {"password_hash", "active", "failed_logins", "locked_until"}
    assert set(fields) <= allowed
    _run(f"UPDATE users SET {', '.join(k + ' = ?' for k in fields)} WHERE username = ?",
         (*fields.values(), username))


# ---------------- claims ----------------
CLAIM_COLUMNS = ["claimant_name", "defendant_name", "claimant_residence", "defendant_residence", "dispute_nature",
                 "country", "province", "city", "case_stage", "summary", "claim_type", "claim_value",
                 "amount_parts", "funding_required", *FACTOR_FIELDS, "lfrs_score", "lfrs_classification",
                 "score_basis"]


def insert_claim(claim, owner=None, is_demo=0):
    cols = [k for k in CLAIM_COLUMNS if k in claim]
    with connect() as c:
        claim_id = _next_id(c, "claims", "claim_id", "LF-")
        names = ["claim_id", "owner", "is_demo", "status", "created_at", "updated_at", *cols]
        c.execute(f"INSERT INTO claims ({','.join(names)}) VALUES ({','.join('?' * len(names))})",
                  [claim_id, owner, is_demo, cfg.ST_REVIEW, now(), now(), *[claim[k] for k in cols]])
    return claim_id


def update_claim(claim_id, **fields):
    allowed = set(CLAIM_COLUMNS) | {"owner", "status", "status_note", "funded_by", "funded_amount"}
    assert set(fields) <= allowed, set(fields) - allowed
    fields["updated_at"] = now()
    _run(f"UPDATE claims SET {', '.join(k + ' = ?' for k in fields)} WHERE claim_id = ?",
         (*fields.values(), claim_id))


def get_all_claims():
    return _all("SELECT * FROM claims ORDER BY created_at DESC, claim_id DESC")


def get_claim_by_id(claim_id):
    return _one("SELECT * FROM claims WHERE claim_id = ?", (claim_id,))


# ---------------- ratings: AI suggestion, seeker's values, law firm's values ----------------
def save_rating(claim_id, source, factors, lfrs_score, rated_by, public_note="", private_note="",
                evidence=None, is_demo=0):
    _run("INSERT OR REPLACE INTO ratings VALUES (?,?,?,?,?,?,?,?,?,?)",
         (claim_id, source, json.dumps(factors), lfrs_score, public_note, private_note,
          json.dumps(evidence or {}), rated_by, is_demo, now()))


def delete_rating(claim_id, source):
    _run("DELETE FROM ratings WHERE claim_id = ? AND source = ?", (claim_id, source))


def get_ratings(claim_id=None):
    rows = (_all("SELECT * FROM ratings WHERE claim_id = ?", (claim_id,)) if claim_id
            else _all("SELECT * FROM ratings"))
    out = {}
    for r in rows:
        r["factors"] = json.loads(r["factors"])
        r["evidence"] = json.loads(r["evidence"] or "{}")
        out.setdefault(r["claim_id"], {})[r["source"]] = r
    return out.get(claim_id, {}) if claim_id else out


# ---------------- KYC ----------------
def save_kyc(username, data):
    fields = ["party_type", "legal_name", "id_number", "phone", "address", "city", "source_of_funds", "is_pep"]
    _run(f"INSERT OR REPLACE INTO kyc (username, {', '.join(fields)}, status, submitted_at) "
         f"VALUES (?{',?' * len(fields)},?,?)",
         (username, *[data[k] for k in fields], cfg.KYC_PENDING, now()))


def get_kyc(username):
    return _one("SELECT * FROM kyc WHERE username = ?", (username,)) if username else None


def get_all_kyc():
    return _all("SELECT k.*, u.full_name, u.role FROM kyc k JOIN users u USING (username) ORDER BY submitted_at DESC")


def review_kyc(username, status, note, reviewer):
    _run("UPDATE kyc SET status = ?, review_note = ?, reviewed_by = ?, reviewed_at = ? WHERE username = ?",
         (status, note, reviewer, now(), username))


# ---------------- documents (stored inside the database) ----------------
_DOC_INFO = "doc_id, claim_id, kyc_username, title, filename, mime, size, visibility, uploaded_by, uploaded_at"


def insert_document(title, filename, mime, content, visibility, uploaded_by, claim_id=None, kyc_username=None):
    with connect() as c:
        return c.execute(
            "INSERT INTO documents (claim_id, kyc_username, title, filename, mime, size, content, visibility, "
            "uploaded_by, uploaded_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (claim_id, kyc_username, title, filename, mime, len(content), content, visibility, uploaded_by,
             now())).lastrowid


def get_documents(claim_id=None, kyc_username=None):
    if claim_id:
        return _all(f"SELECT {_DOC_INFO} FROM documents WHERE claim_id = ? ORDER BY doc_id", (claim_id,))
    return _all(f"SELECT {_DOC_INFO} FROM documents WHERE kyc_username = ? ORDER BY doc_id", (kyc_username,))


def get_document(doc_id):
    return _one("SELECT * FROM documents WHERE doc_id = ?", (doc_id,))


def set_document_visibility(doc_id, visibility):
    _run("UPDATE documents SET visibility = ? WHERE doc_id = ?", (visibility, doc_id))


def delete_kyc_documents(username):
    _run("DELETE FROM documents WHERE kyc_username = ?", (username,))


# ---------------- milestones ----------------
def get_milestones(claim_id=None):
    if claim_id:
        return {r["step"]: r for r in _all("SELECT * FROM milestones WHERE claim_id = ?", (claim_id,))}
    return _all("SELECT * FROM milestones")


def complete_milestone(claim_id, step, released, by):
    _run("INSERT INTO milestones VALUES (?,?,?,?,?)", (claim_id, step, released, by, now()))


# ---------------- investors ----------------
def save_investor_profile(username, name, max_investment, risk_appetite, preferred_claim_type, horizon):
    with connect() as c:
        row = c.execute("SELECT funder_id FROM funders WHERE username = ?", (username,)).fetchone()
        if row:
            c.execute("UPDATE funders SET funder_name=?, max_investment=?, risk_appetite=?, "
                      "preferred_claim_type=?, investment_horizon_months=? WHERE username=?",
                      (name, max_investment, risk_appetite, preferred_claim_type, horizon, username))
            return row["funder_id"]
        fid = _next_id(c, "funders", "funder_id", "FD-")
        c.execute("INSERT INTO funders VALUES (?,?,?,?,?,?,?,?)",
                  (fid, username, name, max_investment, risk_appetite, preferred_claim_type, horizon, now()))
        return fid


def get_investor_profile(username):
    return _one("SELECT * FROM funders WHERE username = ?", (username,))


def get_all_funders():
    return _all("SELECT * FROM funders ORDER BY created_at DESC")


def save_matches(rows):
    """rows: (claim_id, funder_id, score, breakdown dict)"""
    with connect() as c:
        c.executemany("INSERT OR REPLACE INTO matches VALUES (?,?,?,?,?)",
                      [(a, b, s, json.dumps(d), now()) for a, b, s, d in rows])


def save_interest(claim_id, username, amount, message):
    _run("INSERT OR REPLACE INTO interests (claim_id, username, amount, message, status, created_at) "
         "VALUES (?,?,?,?,'Pending',?)", (claim_id, username, amount, message, now()))


def decide_interest(claim_id, username, status, note):
    _run("UPDATE interests SET status = ?, firm_note = ?, decided_at = ? WHERE claim_id = ? AND username = ?",
         (status, note, now(), claim_id, username))


def get_interest(claim_id, username):
    return _one("SELECT * FROM interests WHERE claim_id = ? AND username = ?", (claim_id, username))


def get_interests(username=None):
    sql = ("SELECT i.*, u.full_name FROM interests i JOIN users u USING (username) {} ORDER BY i.created_at DESC")
    return _all(sql.format("WHERE i.username = ?"), (username,)) if username else _all(sql.format(""))


# ---------------- AHP experts and regulatory checklist ----------------
def get_ahp_experts():
    return {r["name"]: json.loads(r["matrix"]) for r in _all("SELECT * FROM ahp_experts ORDER BY created_at")}


def save_ahp_expert(name, matrix):
    _run("INSERT OR REPLACE INTO ahp_experts VALUES (?,?,?)", (name, json.dumps(matrix), now()))


def delete_ahp_expert(name):
    _run("DELETE FROM ahp_experts WHERE name = ?", (name,))


def get_reg_checks(claim_id):
    return {r["item"]: r for r in _all("SELECT * FROM reg_checks WHERE claim_id = ?", (claim_id,))}


def set_reg_check(claim_id, item, done, by):
    if done:
        _run("INSERT OR REPLACE INTO reg_checks VALUES (?,?,?,?)", (claim_id, item, by, now()))
    else:
        _run("DELETE FROM reg_checks WHERE claim_id = ? AND item = ?", (claim_id, item))


# ---------------- audit trail ----------------
def audit(user, action, claim_id=None, detail=""):
    user = user or {}
    _run("INSERT INTO audit_log (at, username, role, action, claim_id, detail) VALUES (?,?,?,?,?,?)",
         (now(), user.get("username"), user.get("role"), action, claim_id, detail))


def get_audit(claim_id=None, limit=1000):
    if claim_id:
        return _all("SELECT * FROM audit_log WHERE claim_id = ? ORDER BY id DESC LIMIT ?", (claim_id, limit))
    return _all("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))


# ---------------- demo data ----------------
def clear_demo():
    """Remove demo accounts, demo claims and anything entered while signed in as a demo account."""
    with connect() as c:
        c.execute("DELETE FROM claims WHERE is_demo = 1 OR owner IN (SELECT username FROM users WHERE is_demo = 1)")
        c.execute("DELETE FROM users WHERE is_demo = 1")
