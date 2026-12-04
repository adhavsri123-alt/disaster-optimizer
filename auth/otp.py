"""
auth/otp.py
-----------
SMS one-time-code (OTP) admin login for the dashboard API (server.py), sent through the Traccar SMS Gateway
with the same configuration and HTTP client as alerts/sms.py.

Flow
  1. request_otp(email, callsign, phone, ip)  -> checks the details against the server-side admin accounts and,
     if they match, texts a 6-digit code to the phone REGISTERED for that account (never the typed one).
     The response is the same whether or not the details match, so it cannot be used to find valid accounts.
  2. verify_otp(email, callsign, otp)         -> constant-time check; on success issues a session token.
  3. get_session(token) / logout(token)       -> 12-hour bearer sessions held in memory.

Configuration (.env, never committed):
  ADMIN_ACCOUNTS_JSON   JSON list of {"email", "callsign", "phone", "role"} (phone: 10 digits or +<cc><number>)
  OTP_SECRET            HMAC key for code hashes (random per process if unset)
  OTP_DEV_ECHO          "1" logs the code, but only when SMS_PROVIDER=dryrun (for local testing)
  OTP_COUNTRY_CODE      prefix for 10-digit phones when texting (default 91)
  OTP_ENABLED           "0" turns the SMS step off: admins sign in with email + callsign + phone only
                        (direct_login), still checked on the server. Default / "1": SMS code required.
  OTP_RECIPIENT         optional: if set, EVERY login code is texted to this one number instead of the
                        account's registered phone (the typed phone must still match the account)

Nothing here stores a plain code: only HMAC-SHA256(code) is kept, and it is deleted after use or expiry.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from time import strftime
from typing import Dict, List, Optional

from alerts import sms

log = logging.getLogger("qdo.auth")

OTP_TTL_S = 5 * 60
RESEND_COOLDOWN_S = 60
SEND_WINDOW_S = 15 * 60
MAX_SENDS_PER_WINDOW = 5
MAX_ATTEMPTS = 5
LOCKOUT_S = 15 * 60
SESSION_TTL_S = 12 * 3600

_lock = threading.Lock()
_pending: Dict[str, Dict] = {}            # identity key -> {hash, expires, attempts, real}
_sends: Dict[str, List[float]] = {}       # identity key -> send times (rolling window)
_ip_sends: Dict[str, List[float]] = {}    # client ip -> send times (rolling window)
_last_send: Dict[str, float] = {}         # identity key -> last send time
_locked: Dict[str, float] = {}            # identity key -> locked until
_sessions: Dict[str, Dict] = {}           # sha256(token) -> {callsign, role, expires}
_fallback_secret = secrets.token_bytes(32)


class OtpError(Exception):
    """An error the API turns into an HTTP response. `data` holds extra fields (retry_after, attempts_left)."""

    def __init__(self, status: int, code: str, message: str, **data):
        super().__init__(message)
        self.status, self.code, self.message, self.data = status, code, message, data

    def payload(self) -> Dict:
        return {"error": self.code, "message": self.message, **self.data}


# ── configuration ────────────────────────────────────────────────────────────────────────────────

def _digits(v: str) -> str:
    return re.sub(r"\D", "", v or "")


def _accounts() -> List[Dict]:
    sms._load_env()
    raw = os.environ.get("ADMIN_ACCOUNTS_JSON", "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except ValueError:
        log.error("ADMIN_ACCOUNTS_JSON in .env is not valid JSON; no admin can log in")
        return []
    return [a for a in data if isinstance(a, dict) and a.get("email") and a.get("callsign") and a.get("phone")]


def _secret() -> bytes:
    s = os.environ.get("OTP_SECRET", "").strip()
    return s.encode() if s else _fallback_secret


def enabled() -> bool:
    """Is the SMS code step on? (OTP_ENABLED=0 in .env switches it off while the project is being changed.)"""
    sms._load_env()
    return os.environ.get("OTP_ENABLED", "1").strip() != "0"


def configured() -> bool:
    return bool(_accounts())


def _identity(email: str, callsign: str) -> str:
    """Rate-limit / lockout key for the typed details (the same for real and unknown accounts)."""
    return hashlib.sha256(f"{email.strip().lower()}|{callsign.strip().lower()}".encode()).hexdigest()


def _same_phone(a: str, b: str) -> bool:
    da, db = _digits(a), _digits(b)
    return len(da) >= 10 and len(db) >= 10 and da[-10:] == db[-10:]


def _phone_ok(account: Dict, phone: str) -> bool:
    """The typed phone is the account's own number or, when every code goes to OTP_RECIPIENT, that number."""
    r = _recipient()
    return _same_phone(account["phone"], phone) or bool(r and _same_phone(r, phone))


def _match(email: str, callsign: str, phone: str) -> Optional[Dict]:
    e, c = email.strip().lower(), callsign.strip().lower()
    for a in _accounts():
        if a["email"].strip().lower() == e and a["callsign"].strip().lower() == c and _phone_ok(a, phone):
            return a
    return None


def _mismatch_hint(email: str, callsign: str, phone: str) -> str:
    """Which fields failed (for the server console only; no values)."""
    e, c = email.strip().lower(), callsign.strip().lower()
    accts = _accounts()
    by_email = [a for a in accts if a["email"].strip().lower() == e]
    if not by_email:
        return "email is not a registered admin email"
    by_both = [a for a in by_email if a["callsign"].strip().lower() == c]
    if not by_both:
        return "email found, but the callsign does not belong to that email"
    return "email and callsign match, but the phone is neither the account's phone nor OTP_RECIPIENT"


def mask_phone(phone: str) -> str:
    d = _digits(phone)
    return "******" + d[-4:] if len(d) >= 4 else "******"


def _e164(phone: str) -> str:
    if phone.strip().startswith("+"):
        return "+" + _digits(phone)
    d = _digits(phone)
    cc = _digits(os.environ.get("OTP_COUNTRY_CODE", "91")) or "91"
    return f"+{cc}{d}" if len(d) == 10 else f"+{d}"


def _recipient() -> str:
    return os.environ.get("OTP_RECIPIENT", "").strip()


def _hash(code: str) -> str:
    return hmac.new(_secret(), code.encode(), hashlib.sha256).hexdigest()


def _generate_code() -> str:
    return f"{secrets.randbelow(10 ** 6):06d}"


def _scrub(text: str, cfg: Dict) -> str:
    """Remove the gateway URL and token from an error message."""
    for s in (cfg.get("url"), cfg.get("token")):
        if s:
            text = text.replace(s, "<gateway>")
    return text


# ── OTP request / verify ─────────────────────────────────────────────────────────────────────────

def request_otp(email: str, callsign: str, phone: str, ip: str = "") -> Dict:
    if not enabled():
        raise OtpError(409, "otp_disabled", "SMS codes are switched off; sign in with your details.")
    email, callsign, phone = (email or "").strip(), (callsign or "").strip(), (phone or "").strip()
    if not email or not callsign or len(_digits(phone)) < 10:
        raise OtpError(400, "invalid_input", "Enter the admin email, callsign and a full phone number.")
    key, now = _identity(email, callsign), time.time()
    account = _match(email, callsign, phone)

    with _lock:
        until = _locked.get(key, 0)
        if until > now:
            raise OtpError(423, "locked", "Too many wrong codes. Try again later.", retry_after=int(until - now) + 1)
        last = _last_send.get(key)
        if last is not None and now - last < RESEND_COOLDOWN_S:
            wait = int(RESEND_COOLDOWN_S - (now - last)) + 1
            raise OtpError(429, "cooldown", f"Wait {wait} s before requesting another code.", retry_after=wait)
        for store, k in ((_sends, key), (_ip_sends, ip or "?")):
            times = store[k] = [t for t in store.get(k, []) if now - t < SEND_WINDOW_S]
            if len(times) >= MAX_SENDS_PER_WINDOW:
                wait = int(SEND_WINDOW_S - (now - times[0])) + 1
                raise OtpError(429, "too_many", "Too many codes requested. Try again later.", retry_after=wait)
        _sends[key].append(now)
        _ip_sends[ip or "?"].append(now)
        _last_send[key] = now
        code = _generate_code() if account else None
        # Unknown details get a record no code can match, so verify behaves the same for them.
        _pending[key] = {"hash": _hash(code) if code else secrets.token_hex(32), "expires": now + OTP_TTL_S,
                         "attempts": 0, "real": bool(account)}

    if not account:
        # Server console only (the browser gets the generic reply). No typed details are logged.
        log.warning("OTP request did not match any admin account (%s); no SMS sent",
                    _mismatch_hint(email, callsign, phone))
    if account:
        cfg = sms._config()
        to = _e164(_recipient() or account["phone"])
        # Same plain style as the incident alerts (which are delivered); avoids "OTP"/"code" wording
        message = (f"QDO ADMIN LOGIN: your sign-in number is {code}. "
                   f"It is valid for 5 minutes. Requested {strftime('%H:%M:%S')}. Do not share it.")
        if cfg["provider"] == "dryrun":
            if os.environ.get("OTP_DEV_ECHO", "").strip() == "1":
                log.warning("OTP for %s: %s (dry run, SMS not sent)", mask_phone(to), code)
        else:
            try:
                if not cfg["url"] or not cfg["token"]:
                    raise RuntimeError("SMS gateway URL or token is not configured on the server")
                reply = sms._post(cfg["url"], cfg["token"], to, message)
                log.warning("OTP SMS for %s accepted by the %s gateway (%s)", mask_phone(to), cfg["provider"],
                            _scrub(str(reply), cfg))
            except Exception as exc:
                with _lock:
                    _pending.pop(key, None)
                    _last_send.pop(key, None)   # allow an immediate retry
                reason = exc.args[0] if isinstance(exc, RuntimeError) and exc.args else sms._describe(exc)
                log.error("OTP SMS to %s failed: %s", mask_phone(to), _scrub(str(reason), cfg))
                raise OtpError(502, "sms_failed", f"Could not send the SMS: {_scrub(str(reason), cfg)}.")
    del code
    # With a fixed recipient every request shows the same mask, so the reply still reveals nothing.
    shown = _recipient() or (account["phone"] if account else phone)
    return {"ok": True, "masked_phone": mask_phone(shown),
            "expires_in": OTP_TTL_S, "resend_in": RESEND_COOLDOWN_S}


def verify_otp(email: str, callsign: str, otp: str) -> Dict:
    if not enabled():
        raise OtpError(409, "otp_disabled", "SMS codes are switched off; sign in with your details.")
    key, now = _identity(email or "", callsign or ""), time.time()
    otp = _digits(otp)
    with _lock:
        until = _locked.get(key, 0)
        if until > now:
            raise OtpError(423, "locked", "Too many wrong codes. Try again later.", retry_after=int(until - now) + 1)
        rec = _pending.get(key)
        if rec is None:
            raise OtpError(400, "no_code", "No active code. Request a new one.")
        if now > rec["expires"]:
            _pending.pop(key, None)
            raise OtpError(410, "expired", "This code has expired. Request a new one.")
        ok = len(otp) == 6 and hmac.compare_digest(_hash(otp), rec["hash"])
        if not (ok and rec["real"]):
            rec["attempts"] += 1
            left = MAX_ATTEMPTS - rec["attempts"]
            if left <= 0:
                _pending.pop(key, None)
                _locked[key] = now + LOCKOUT_S
                raise OtpError(423, "locked", "Too many wrong codes. Try again in 15 minutes.", retry_after=LOCKOUT_S)
            raise OtpError(401, "wrong_code", f"Wrong code. {left} attempt(s) left.", attempts_left=left)
        _pending.pop(key, None)
        _sends.pop(key, None)
        _last_send.pop(key, None)

    account = next((a for a in _accounts()
                    if _identity(a["email"], a["callsign"]) == key), None)
    if account is None:   # removed from .env between request and verify
        raise OtpError(401, "wrong_code", "Wrong code.", attempts_left=0)
    return _new_session(account, now)


def _new_session(account: Dict, now: float) -> Dict:
    token = secrets.token_urlsafe(32)
    sess = {"callsign": account["callsign"], "role": account.get("role") or "Admin", "expires": now + SESSION_TTL_S}
    with _lock:
        _sessions[hashlib.sha256(token.encode()).hexdigest()] = sess
    return {"ok": True, "token": token, "callsign": sess["callsign"], "role": sess["role"],
            "expires_at": int(sess["expires"])}


def direct_login(email: str, callsign: str, phone: str, ip: str = "") -> Dict:
    """Sign-in without the SMS step, used only while OTP_ENABLED=0. Details are still checked on the server,
    and wrong attempts share the OTP send limit (5 per 15 minutes per IP)."""
    if enabled():
        raise OtpError(409, "otp_required", "SMS code sign-in is on; request a code instead.")
    email, callsign, phone = (email or "").strip(), (callsign or "").strip(), (phone or "").strip()
    if not email or not callsign or len(_digits(phone)) < 10:
        raise OtpError(400, "invalid_input", "Enter the admin email, callsign and a full phone number.")
    now = time.time()
    with _lock:
        k = ip or "?"
        fails = _ip_sends[k] = [t for t in _ip_sends.get(k, []) if now - t < SEND_WINDOW_S]
        if len(fails) >= MAX_SENDS_PER_WINDOW:
            wait = int(SEND_WINDOW_S - (now - fails[0])) + 1
            raise OtpError(429, "too_many", "Too many failed sign-ins. Try again later.", retry_after=wait)
    account = _match(email, callsign, phone)
    if not account:
        log.warning("Admin sign-in (SMS step off) did not match any admin account (%s)",
                    _mismatch_hint(email, callsign, phone))
        with _lock:
            _ip_sends.setdefault(ip or "?", []).append(now)
        raise OtpError(401, "invalid_details", "Invalid admin details.")
    return _new_session(account, now)


# ── sessions ─────────────────────────────────────────────────────────────────────────────────────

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
    """Clear all codes, limits and sessions (tests)."""
    with _lock:
        for d in (_pending, _sends, _ip_sends, _last_send, _locked, _sessions):
            d.clear()
