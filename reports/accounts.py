"""
reports/accounts.py
-------------------
Sign-in for verified campus students and staff who may submit incident reports.

Only accounts listed by the administrators can sign in; passwords are stored as PBKDF2-SHA256 hashes
(make one with:  python scripts/hash_reporter_password.py).

Configuration (.env, never committed):
  REPORTER_ACCOUNTS_JSON  JSON list of {"id", "name", "role", "password_hash", "active"}
                          id: college USN / staff ID; role: "student", "staff" or "user"; active: false disables the account
                          password_hash: "pbkdf2_sha256$<iterations>$<salt hex>$<hash hex>"

Reporter sessions are separate from admin sessions: a reporter token never passes the admin check.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from typing import Dict, List, Optional

from alerts import sms

log = logging.getLogger("qdo.reports")

SESSION_TTL_S = 12 * 3600
FAIL_WINDOW_S = 15 * 60
MAX_FAILS = 5
ITERATIONS = 600_000
ROLES = ("student", "staff", "user")

_lock = threading.Lock()
_sessions: Dict[str, Dict] = {}     # sha256(token) -> {id, name, role, expires}
_fails: Dict[str, List[float]] = {}  # id|ip -> failure times
_dummy = "pbkdf2_sha256$%d$%s$%s" % (ITERATIONS, "00" * 16, "00" * 32)


class AccountError(Exception):
    def __init__(self, status: int, code: str, message: str, **data):
        super().__init__(message)
        self.status, self.code, self.message, self.data = status, code, message, data

    def payload(self) -> Dict:
        return {"error": self.code, "message": self.message, **self.data}


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        algo, it, salt, digest = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(dk.hex(), digest)
    except (ValueError, TypeError):
        return False


def _accounts() -> List[Dict]:
    sms._load_env()
    raw = os.environ.get("REPORTER_ACCOUNTS_JSON", "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        log.error("REPORTER_ACCOUNTS_JSON in .env is not valid JSON; no student/staff can sign in")
        return []
    return [a for a in data if isinstance(a, dict) and a.get("id") and a.get("password_hash")
            and str(a.get("role", "")).lower() in ROLES and a.get("active", True) is not False]


def configured() -> int:
    return len(_accounts())


def login(user_id: str, password: str, ip: str = "") -> Dict:
    user_id, password = (user_id or "").strip(), password or ""
    if not user_id or not password:
        raise AccountError(400, "invalid_input", "Enter your campus ID and password.")
    key = f"{user_id.lower()}|{ip or '?'}"
    now = time.time()
    with _lock:
        fails = _fails[key] = [t for t in _fails.get(key, []) if now - t < FAIL_WINDOW_S]
        if len(fails) >= MAX_FAILS:
            raise AccountError(429, "too_many", "Too many failed sign-ins. Try again later.",
                               retry_after=int(FAIL_WINDOW_S - (now - fails[0])) + 1)
    acct = next((a for a in _accounts() if str(a["id"]).strip().lower() == user_id.lower()), None)
    ok = check_password(password, acct["password_hash"] if acct else _dummy)   # same work for unknown IDs
    if not acct or not ok:
        with _lock:
            _fails.setdefault(key, []).append(now)
        raise AccountError(401, "invalid_details", "Invalid campus ID or password.")
    token = secrets.token_urlsafe(32)
    sess = {"id": str(acct["id"]).strip(), "name": str(acct.get("name", "")).strip(),
            "role": str(acct["role"]).lower(), "expires": now + SESSION_TTL_S}
    with _lock:
        _sessions[hashlib.sha256(token.encode()).hexdigest()] = sess
    return {"ok": True, "token": token, "id": sess["id"], "name": sess["name"], "role": sess["role"],
            "expires_at": int(sess["expires"])}


def get_session(token: Optional[str]) -> Optional[Dict]:
    if not token:
        return None
    h = hashlib.sha256(token.encode()).hexdigest()
    with _lock:
        s = _sessions.get(h)
        if s and s["expires"] < time.time():
            _sessions.pop(h, None)
            s = None
    return dict(s) if s else None


def logout(token: Optional[str]) -> None:
    if token:
        with _lock:
            _sessions.pop(hashlib.sha256(token.encode()).hexdigest(), None)


def reset_state() -> None:
    with _lock:
        _sessions.clear()
        _fails.clear()
