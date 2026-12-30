"""Accounts: registration, login and the single law firm (admin) account.

Passwords are stored as salted scrypt hashes. Accounts from the first version used plain SHA-256;
those are upgraded automatically the next time their owner signs in.
"""
import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta

import config as cfg
import database as db

MAX_FAILED = 5
LOCK_MINUTES = 10
_SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)
_setup_code = None


def hash_password(password):
    salt = os.urandom(16)
    return f"scrypt${salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT).hex()}"


def verify_password(password, stored):
    if stored.startswith("scrypt$"):
        _, salt, digest = stored.split("$")
        return hmac.compare_digest(
            hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT).hex(), digest)
    return hmac.compare_digest(hashlib.sha256(password.encode()).hexdigest(), stored)   # first version


def password_problem(password):
    if len(password) < 8:
        return "The password needs at least 8 characters."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "The password needs at least one letter and one number."
    return None


def register_user(username, password, full_name, role):
    """Return (ok, message). Only the two public roles can be registered here."""
    username, full_name = username.strip(), full_name.strip()
    if role not in cfg.SIGNUP_ROLES:
        return False, "This role cannot be registered."
    if not username or not full_name:
        return False, "Please fill in the username and full name."
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", username):
        return False, "The username needs 3 to 30 letters, numbers, dots, dashes or underscores (no spaces)."
    problem = password_problem(password)
    if problem:
        return False, problem
    if not db.insert_user(username, hash_password(password), full_name, role):
        return False, "This username is already taken."
    db.audit({"username": username, "role": role}, "Account created")
    return True, "Account created. Please go to the Login tab."


def login_user(username, password):
    """Return (user, None) on success or (None, reason)."""
    username = username.strip()
    user = db.get_user(username)
    if user is None:
        return None, "Invalid username or password."
    if user["locked_until"] and datetime.fromisoformat(user["locked_until"]) > datetime.now():
        return None, f"Too many wrong attempts. Try again after {user['locked_until'][11:16]}."
    if not verify_password(password, user["password_hash"]):
        failed = user["failed_logins"] + 1
        if failed >= MAX_FAILED:
            until = (datetime.now() + timedelta(minutes=LOCK_MINUTES)).isoformat(timespec="seconds")
            db.update_user(username, failed_logins=0, locked_until=until)
            db.audit(user, "Login locked", detail=f"{MAX_FAILED} wrong passwords")
        else:
            db.update_user(username, failed_logins=failed)
        return None, "Invalid username or password."
    if not user["active"]:
        return None, f"This account is disabled. Please contact {cfg.FIRM_NAME}."
    changes = {"failed_logins": 0, "locked_until": None}
    if not user["password_hash"].startswith("scrypt$"):
        changes["password_hash"] = hash_password(password)
    db.update_user(username, **changes)
    db.audit(user, "Signed in")
    return {k: user[k] for k in ("username", "full_name", "role")}, None


def current_user(session_user):
    """Re-read the signed-in user, so a disabled or deleted account loses access at once."""
    user = db.get_user(session_user["username"]) if session_user else None
    if not user or not user["active"]:
        return None
    return {k: user[k] for k in ("username", "full_name", "role")}


def change_password(username, old, new):
    user = db.get_user(username)
    if not verify_password(old, user["password_hash"]):
        return False, "The current password is not correct."
    problem = password_problem(new)
    if problem:
        return False, problem
    db.update_user(username, password_hash=hash_password(new))
    db.audit(user, "Password changed")
    return True, "Password changed."


# ---------------- first start: the law firm account ----------------
def setup_code():
    """One-time code printed in the terminal, so only the person running the server can create the
    administrator account (important when the app is reachable from the internet)."""
    global _setup_code
    if _setup_code is None:
        _setup_code = secrets.token_hex(3).upper()
        print(f"\n{'=' * 62}\n  LitFund Pakistan - first start\n"
              f"  Setup code for the {cfg.FIRM_NAME} account:  {_setup_code}\n{'=' * 62}\n", flush=True)
    return _setup_code


def create_firm_account(username, password, code):
    if db.get_firm_user():
        return False, "The law firm account already exists."
    if not hmac.compare_digest(code.strip().upper(), setup_code()):
        return False, "The setup code is not correct. It is shown in the terminal window that runs the app."
    username = username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", username):
        return False, "The username needs 3 to 30 letters, numbers, dots, dashes or underscores (no spaces)."
    problem = password_problem(password)
    if problem:
        return False, problem
    if not db.insert_user(username, hash_password(password), cfg.FIRM_NAME, cfg.ROLE_FIRM):
        return False, "This username is already taken."
    db.audit({"username": username, "role": cfg.ROLE_FIRM}, "Law firm account created")
    return True, "The law firm account is ready. Please sign in."
