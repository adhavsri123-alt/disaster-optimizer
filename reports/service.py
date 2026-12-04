"""
reports/service.py
------------------
Incident-report workflow with SMS approval.

  Student report  -> stored as "Pending approval"
                     -> approval request (with the incident ID) to the APPROVER number only
                        (with a one-time Approve/Reject link when REPORT_APPROVAL_BASE_URL is set)
                     -> approver opens the link and taps Approve (or replies "YES <ID>"): status Approved,
                        dispatch alert to the NOTIFY number; Reject (or "NO <ID>"): status Rejected, no dispatch
  Admin report      -> stored as Approved and the dispatch alert goes to the NOTIFY number straight away.

The approver never receives general or dispatch alerts. Replies are accepted only through the SMS webhook
(shared-secret header) and only from the approver's number; each provider delivery is processed once and each
report can be decided once (an atomic Pending -> Approved/Rejected transition). Every step is written to the
audit table and every SMS attempt to sms_log. Nobody is scored or penalized; records stay for human review.

Numbers are picked from the existing configuration (ALERT_PHONES, OTP_RECIPIENT, ADMIN_ACCOUNTS_JSON) by their
last four digits; if a suffix matches no number or more than one, nothing is sent and the failure is logged.

Configuration (.env, never committed):
  REPORT_ADMIN_LAST4      last 4 digits of the approver's configured number
  REPORT_NOTIFY_LAST4     last 4 digits of the number that receives report notices and dispatch alerts
  REPORT_APPROVAL_ROLES   roles whose reports need approval (default "student,staff,user"; every non-admin report needs it anyway)
  REPORT_APPROVAL_BASE_URL  address the approver's phone can open, e.g. http://<this PC's Wi-Fi IP>:8001
                          (run.py's LAN listener); approval links expire after REPORT_LINK_HOURS (default 24)
  SMS_WEBHOOK_SECRET      shared secret the SMS forwarder must send in the X-QDO-Webhook-Secret header
  OTP_COUNTRY_CODE        prefix for 10-digit numbers (default 91)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from alerts import sms
from reports import store

log = logging.getLogger("qdo.reports")

TYPES = ("Fire", "Medical", "Accident", "Flood", "Other")
_REPLY = re.compile(r"^\s*(YES|NO)\s+INC-?(\d{1,9})\s*[.!]?\s*$", re.IGNORECASE)


class ReportError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message

    def payload(self) -> Dict:
        return {"error": self.code, "message": self.message}


# ── configured numbers, matched by last four digits ─────────────────────────────────────────────────────

def _digits(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def _known_numbers() -> List[str]:
    """Every phone already configured for the project, as full digit strings (country code added to 10 digits)."""
    sms._load_env()
    raw = [p for p in os.environ.get("ALERT_PHONES", "").split(",")]
    raw.append(os.environ.get("OTP_RECIPIENT", ""))
    try:
        raw += [a.get("phone", "") for a in json.loads(os.environ.get("ADMIN_ACCOUNTS_JSON", "") or "[]")
                if isinstance(a, dict)]
    except ValueError:
        pass
    cc = _digits(os.environ.get("OTP_COUNTRY_CODE", "91")) or "91"
    out = []
    for p in raw:
        d = _digits(p)
        if len(d) == 10:
            d = cc + d
        if len(d) >= 11 and d not in out:
            out.append(d)
    return out


def _last4(var: str) -> str:
    sms._load_env()
    v = _digits(os.environ.get(var, ""))
    return v if len(v) == 4 else ""


def resolve(var: str) -> Tuple[Optional[str], str]:
    """(+E164 number, "") for the unique configured number ending in the digits in `var`, else (None, reason)."""
    tail = _last4(var)
    if not tail:
        return None, f"{var} is not set to 4 digits"
    hits = [n for n in _known_numbers() if n.endswith(tail)]
    if len(hits) != 1:
        return None, f"{var}: {'no' if not hits else 'more than one'} configured number ends in {tail}"
    return "+" + hits[0], ""


def approval_roles() -> List[str]:
    sms._load_env()
    return [r.strip().lower() for r in os.environ.get("REPORT_APPROVAL_ROLES", "student,staff,user").split(",") if r.strip()]


def config_status() -> Dict:
    a, ra = resolve("REPORT_ADMIN_LAST4")
    n, rn = resolve("REPORT_NOTIFY_LAST4")
    return {"approver": (a[-4:] if a else None), "approver_problem": ra or None,
            "notify": (n[-4:] if n else None), "notify_problem": rn or None,
            "webhook_secret_set": bool(_webhook_secret()), "approval_roles": approval_roles(),
            "db_path_configured": bool(os.environ.get("REPORTS_DB_PATH", "").strip())}


# ── outgoing SMS (always logged) ─────────────────────────────────────────────────────────────────────

def _send(ref: Optional[str], purpose: str, var: str, message: str) -> Dict:
    to, problem = resolve(var)
    if not to:
        store.log_sms(ref, purpose, _last4(var), "failed", problem)
        log.warning("Report SMS (%s, %s) not sent: %s", purpose, ref, problem)
        return {"status": "failed", "detail": problem}
    res = sms.send_text(to, message)
    store.log_sms(ref, purpose, to[-4:], res["status"], res.get("detail", ""))
    return res


IST = timezone(timedelta(hours=5, minutes=30))


def ist(iso_utc: str) -> str:
    """'2026-12-04T10:05:11+00:00' -> '04 Dec 2026, 15:35 IST'."""
    try:
        return datetime.fromisoformat(iso_utc).astimezone(IST).strftime("%d %b %Y, %H:%M IST")
    except (TypeError, ValueError):
        return str(iso_utc)


def _dispatch_text(r: Dict) -> str:
    return (f"QDO EMERGENCY ALERT {r['ref']}: {r['type']} at {r['location']}. Severity {r['severity']}/5, "
            f"{r['people']} people affected. Reported by {r['reporter_id']} ({r['reporter_role']}) on {ist(r['created_at'])}.")


def _dispatch(r: Dict, actor: str) -> Dict:
    res = _send(r["ref"], "dispatch_alert", "REPORT_NOTIFY_LAST4", _dispatch_text(r))
    store.audit(r["ref"], actor, "dispatch_alert", res["status"])
    return res


# ── submission ───────────────────────────────────────────────────────────────────────────────────────

def _clean(location: str, itype: str, severity, people, description: str) -> Tuple[str, str, int, int, str]:
    location = re.sub(r"\s+", " ", str(location or "")).strip()[:80]
    itype = next((t for t in TYPES if t.lower() == str(itype or "").strip().lower()), "")
    try:
        severity, people = int(severity), int(people)
    except (TypeError, ValueError):
        raise ReportError(400, "invalid_input", "Severity and people must be numbers.")
    description = str(description or "").strip()[:500]
    if not location:
        raise ReportError(400, "invalid_input", "Enter the location.")
    if not itype:
        raise ReportError(400, "invalid_input", f"Type must be one of: {', '.join(TYPES)}.")
    if not 1 <= severity <= 5 or not 0 <= people <= 5000:
        raise ReportError(400, "invalid_input", "Severity must be 1-5 and people 0-5000.")
    return location, itype, severity, people, description


def submit(reporter: Dict, location: str, itype: str, severity, people, description: str = "",
           source: str = "report_form") -> Dict:
    """reporter: {id, name, role}. User reports wait for approval; admin reports are approved and dispatched."""
    location, itype, severity, people, description = _clean(location, itype, severity, people, description)
    # Every non-admin (User) report waits for the admin's YES/NO; only admin reports dispatch at once.
    needs_approval = reporter["role"].lower() != "admin"
    r = store.create_report(reporter, source, location, itype, severity, people, description,
                            store.PENDING if needs_approval else store.APPROVED)
    actor = f"{reporter['role']}:{reporter['id']}"
    store.audit(r["ref"], actor, "submitted",
                f"{itype} at {location}, severity {severity}, people {people}; status {r['status_label']}")
    sms_result: Dict = {}
    if needs_approval:
        link = _new_link(r["ref"])
        tail = (f" Approve/reject: {link}" if link else f" Reply YES {r['ref']} or NO {r['ref']}.")
        sms_result["approval_request"] = _send(
            r["ref"], "approval_request", "REPORT_ADMIN_LAST4",
            f"QDO report {r['ref']} pending approval: {itype} at {location}, severity {severity}/5, {people} people."
            f" Reported by {reporter['id']} on {ist(r['created_at'])}.{tail}")["status"]
    else:
        sms_result["dispatch_alert"] = _dispatch(r, actor)["status"]
    return {"ok": True, "report": public(r), "sms": sms_result}


def record_dashboard_alert(admin: Dict, location: str, itype: str, severity, people, result: Dict) -> None:
    """Log an incident the admin raised from the dashboard (its alert SMS was already sent by alerts/sms.py)."""
    try:
        severity, people = int(severity), int(people)
    except (TypeError, ValueError):
        severity, people = 0, 0
    r = store.create_report({"id": admin.get("callsign", "admin"), "name": "", "role": "admin"}, "dashboard",
                            str(location)[:80], str(itype)[:20], severity, people, "", store.APPROVED)
    store.audit(r["ref"], f"admin:{admin.get('callsign', '')}", "submitted", "dashboard incident; no approval needed")
    status = ("dry_run" if result.get("dry_run") else "skipped" if result.get("skipped")
              else "sent" if result.get("sent") else "failed")
    detail = result.get("skipped") or "; ".join(result.get("errors") or []) or f"{result.get('sent', 0)} sent"
    store.log_sms(r["ref"], "dispatch_alert", "", status, detail)


# ── decisions ────────────────────────────────────────────────────────────────────────────────────────

def decide(ref: str, approve: bool, actor: str, channel: str, note: str = "") -> Dict:
    r = store.get_report(ref)
    if not r:
        store.audit(ref, actor, "decision_ignored", f"{channel}: unknown incident ID")
        return {"ok": False, "result": "unknown_id"}
    if not store.decide(ref, store.APPROVED if approve else store.REJECTED, actor, channel, note):
        store.audit(ref, actor, "duplicate_decision_ignored",
                    f"{channel}: {'YES' if approve else 'NO'} after report was already {r['status_label']}")
        return {"ok": False, "result": "already_decided", "status": r["status"]}
    store.audit(ref, actor, "approved" if approve else "rejected", f"via {channel}" + (f": {note}" if note else ""))
    r = store.get_report(ref)
    out = {"ok": True, "result": "approved" if approve else "rejected", "report": public(r)}
    if approve:
        out["dispatch_alert"] = _dispatch(r, actor)["status"]
    return out


# ── one-time approval links (sent only to the approver's number) ─────────────────────────────────────

def _link_base() -> str:
    sms._load_env()
    return os.environ.get("REPORT_APPROVAL_BASE_URL", "").strip().rstrip("/")


def _new_link(ref: str) -> Optional[str]:
    base = _link_base()
    if not base:
        return None
    try:
        hours = max(1, min(168, int(os.environ.get("REPORT_LINK_HOURS", "24"))))
    except ValueError:
        hours = 24
    token = secrets.token_urlsafe(16)
    store.add_link(hashlib.sha256(token.encode()).hexdigest(), ref, time.time() + hours * 3600)
    return f"{base}/a/{token}"


def _link(token: str) -> Tuple[Optional[Dict], str]:
    """(report, "") for a valid link, else (report-or-None, reason)."""
    if not token or len(token) > 64:
        return None, "invalid"
    row = store.get_link(hashlib.sha256(token.encode()).hexdigest())
    if not row:
        return None, "invalid"
    r = store.get_report(row["ref"])
    if row["used_at"] or (r and r["status"] != store.PENDING):
        return r, "decided"
    if time.time() > row["expires_at"]:
        return r, "expired"
    return r, ""


def link_view(token: str) -> Tuple[Optional[Dict], str]:
    r, why = _link(token)
    return (public(r) if r else None), why


def link_decide(token: str, approve: bool) -> Dict:
    r, why = _link(token)
    if why:
        if r:
            store.audit(r["ref"], "approver-link", "decision_ignored", f"link: {why}")
        return {"ok": False, "result": why, "report": public(r) if r else None}
    approver, _ = resolve("REPORT_ADMIN_LAST4")
    out = decide(r["ref"], approve, f"approver:{approver[-4:] if approver else _last4('REPORT_ADMIN_LAST4')}", "sms_link")
    store.use_link(hashlib.sha256(token.encode()).hexdigest())
    return out


def _webhook_secret() -> str:
    sms._load_env()
    return os.environ.get("SMS_WEBHOOK_SECRET", "").strip()


def handle_inbound(secret_header: str, fields: Dict) -> Tuple[int, Dict]:
    """Process one webhook delivery. Returns (HTTP status, body)."""
    expected = _webhook_secret()
    if not expected:
        return 503, {"error": "webhook_disabled", "message": "SMS_WEBHOOK_SECRET is not configured."}
    if not hmac.compare_digest((secret_header or "").encode(), expected.encode()):
        log.warning("SMS webhook call rejected: bad or missing secret")
        return 401, {"error": "unauthorized"}
    pick = lambda *ks: next((str(fields[k]) for k in ks if fields.get(k) not in (None, "")), "")
    sender = pick("from", "From", "sender", "phone", "number", "msisdn")
    text = pick("message", "text", "body", "Body", "msg", "content")[:160]
    msg_id = pick("id", "message_id", "messageId", "MessageSid", "sms_id", "smsId")
    sl4 = _digits(sender)[-4:]
    key = "id:" + msg_id if msg_id else "h:" + hashlib.sha256(f"{_digits(sender)}|{text}|{pick('timestamp', 'sentStamp', 'receivedStamp', 'date')}".encode()).hexdigest()
    if not store.claim_inbound(key, sl4, text):
        store.audit(None, f"sms:{sl4}", "duplicate_delivery_ignored", "same webhook delivery received again")
        return 200, {"ok": True, "result": "duplicate_delivery"}
    approver, problem = resolve("REPORT_ADMIN_LAST4")
    if not approver or _digits(sender)[-10:] != approver[-10:] or len(_digits(sender)) < 10:
        store.set_inbound_result(key, "ignored_sender")
        store.audit(None, f"sms:{sl4}", "reply_ignored", "sender is not the configured approver number"
                    + (f" ({problem})" if problem else ""))
        return 200, {"ok": True, "result": "ignored_sender"}
    m = _REPLY.match(text)
    if not m:
        store.set_inbound_result(key, "unrecognized")
        store.audit(None, f"approver:{sl4}", "reply_unrecognized", "expected 'YES <ID>' or 'NO <ID>'")
        return 200, {"ok": True, "result": "unrecognized"}
    ref = f"INC-{int(m.group(2)):05d}"
    res = decide(ref, m.group(1).upper() == "YES", f"approver:{sl4}", "sms")
    store.set_inbound_result(key, res["result"])
    return 200, {"ok": True, "result": res["result"], "ref": ref}


# ── views ────────────────────────────────────────────────────────────────────────────────────────────

def public(r: Dict) -> Dict:
    keys = ("ref", "location", "type", "severity", "people", "description", "status", "status_label",
            "created_at", "decided_at")
    return {k: r.get(k) for k in keys}


def admin_view(ref: str) -> Optional[Dict]:
    r = store.get_report(ref)
    if not r:
        return None
    r.pop("id", None)
    return {**r, "audit": store.audit_for(ref), "sms": store.sms_for(ref)}
