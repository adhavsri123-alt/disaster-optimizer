"""
reports/store.py
----------------
Durable SQLite storage for campus incident reports and their audit history.

Tables
  reports   one row per report: reporter, incident details, status, decision, timestamps
  audit     append-only history: submissions, approvals, rejections, ignored/duplicate replies
  sms_log   every outgoing SMS attempt (purpose, last 4 digits of the recipient, delivery status)
  inbound   every inbound webhook message key, so the same provider delivery is never processed twice

Nothing is ever deleted or scored: records stay available for authorized human review.
Phone numbers are stored only as their last four digits.

Configuration (.env, never committed):
  REPORTS_DB_PATH   path of the SQLite file (default: data/reports.db, git-ignored)
"""

from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Dict, List, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_lock = threading.RLock()
_conn: Optional[sqlite3.Connection] = None
_conn_path: Optional[str] = None

PENDING, APPROVED, REJECTED = "pending_approval", "approved", "rejected"
STATUS_LABEL = {PENDING: "Pending approval", APPROVED: "Approved", REJECTED: "Rejected"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ref TEXT UNIQUE,
  reporter_id TEXT NOT NULL, reporter_name TEXT, reporter_role TEXT NOT NULL, source TEXT NOT NULL,
  location TEXT NOT NULL, type TEXT NOT NULL, severity INTEGER NOT NULL, people INTEGER NOT NULL, description TEXT,
  status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  decided_at TEXT, decided_by TEXT, decision_channel TEXT, decision_note TEXT
);
CREATE TABLE IF NOT EXISTS audit (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT
);
CREATE TABLE IF NOT EXISTS sms_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT, at TEXT NOT NULL, purpose TEXT NOT NULL, to_last4 TEXT,
  status TEXT NOT NULL, detail TEXT
);
CREATE TABLE IF NOT EXISTS inbound (
  key TEXT PRIMARY KEY, at TEXT NOT NULL, from_last4 TEXT, text TEXT, result TEXT
);
CREATE TABLE IF NOT EXISTS approval_links (
  token_hash TEXT PRIMARY KEY, ref TEXT NOT NULL, created_at TEXT NOT NULL, expires_at REAL NOT NULL, used_at TEXT
);
CREATE TABLE IF NOT EXISTS user_logins (
  id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, user_id TEXT NOT NULL, name TEXT, role TEXT,
  result TEXT NOT NULL, ip TEXT
);
CREATE INDEX IF NOT EXISTS audit_ref ON audit(ref);
CREATE INDEX IF NOT EXISTS sms_ref ON sms_log(ref);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_path() -> str:
    p = os.environ.get("REPORTS_DB_PATH", "").strip() or os.path.join("data", "reports.db")
    return p if os.path.isabs(p) else os.path.join(_ROOT, p)


def conn() -> sqlite3.Connection:
    """One shared connection per configured path (re-opened if REPORTS_DB_PATH changes, e.g. in tests)."""
    global _conn, _conn_path
    path = db_path()
    with _lock:
        if _conn is None or _conn_path != path:
            if _conn is not None:
                _conn.close()
            os.makedirs(os.path.dirname(path), exist_ok=True)
            _conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _conn.executescript(_SCHEMA)
            _conn_path = path
        return _conn


def close() -> None:
    global _conn, _conn_path
    with _lock:
        if _conn is not None:
            _conn.close()
        _conn, _conn_path = None, None


def _row(r: Optional[sqlite3.Row]) -> Optional[Dict]:
    if r is None:
        return None
    d = dict(r)
    if "status" in d:
        d["status_label"] = STATUS_LABEL.get(d["status"], d["status"])
    return d


def create_report(reporter: Dict, source: str, location: str, itype: str, severity: int, people: int,
                  description: str, status: str) -> Dict:
    t = now_iso()
    with _lock:
        c = conn()
        cur = c.execute(
            "INSERT INTO reports (reporter_id, reporter_name, reporter_role, source, location, type, severity, people,"
            " description, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (reporter["id"], reporter.get("name", ""), reporter["role"], source, location, itype, severity, people,
             description, status, t, t))
        ref = f"INC-{cur.lastrowid:05d}"
        c.execute("UPDATE reports SET ref=? WHERE id=?", (ref, cur.lastrowid))
    return get_report(ref)


def get_report(ref: str) -> Optional[Dict]:
    return _row(conn().execute("SELECT * FROM reports WHERE ref=?", (ref,)).fetchone())


def list_reports(status: Optional[str] = None, reporter_id: Optional[str] = None, limit: int = 200) -> List[Dict]:
    q, args = "SELECT * FROM reports", []
    conds = []
    if status:
        conds.append("status=?"); args.append(status)
    if reporter_id:
        conds.append("reporter_id=?"); args.append(reporter_id)
    if conds:
        q += " WHERE " + " AND ".join(conds)
    q += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    return [_row(r) for r in conn().execute(q, args).fetchall()]


def decide(ref: str, new_status: str, actor: str, channel: str, note: str = "") -> bool:
    """Atomically move a report out of Pending approval. Returns False if it was already decided (no change)."""
    t = now_iso()
    with _lock:
        cur = conn().execute(
            "UPDATE reports SET status=?, decided_at=?, decided_by=?, decision_channel=?, decision_note=?, updated_at=?"
            " WHERE ref=? AND status=?", (new_status, t, actor, channel, note, t, ref, PENDING))
        return cur.rowcount == 1


def audit(ref: Optional[str], actor: str, action: str, detail: str = "") -> None:
    conn().execute("INSERT INTO audit (ref, at, actor, action, detail) VALUES (?,?,?,?,?)",
                   (ref, now_iso(), actor, action, detail))


def audit_for(ref: str) -> List[Dict]:
    return [dict(r) for r in conn().execute("SELECT at, actor, action, detail FROM audit WHERE ref=? ORDER BY id", (ref,))]


def recent_audit(limit: int = 100) -> List[Dict]:
    return [dict(r) for r in conn().execute(
        "SELECT ref, at, actor, action, detail FROM audit ORDER BY id DESC LIMIT ?", (int(limit),))]


def log_sms(ref: Optional[str], purpose: str, to_last4: str, status: str, detail: str = "") -> None:
    conn().execute("INSERT INTO sms_log (ref, at, purpose, to_last4, status, detail) VALUES (?,?,?,?,?,?)",
                   (ref, now_iso(), purpose, to_last4, status, detail))


def sms_for(ref: str) -> List[Dict]:
    return [dict(r) for r in conn().execute(
        "SELECT at, purpose, to_last4, status, detail FROM sms_log WHERE ref=? ORDER BY id", (ref,))]


def claim_inbound(key: str, from_last4: str, text: str) -> bool:
    """Record an inbound message key; False if this exact delivery was already processed."""
    try:
        conn().execute("INSERT INTO inbound (key, at, from_last4, text, result) VALUES (?,?,?,?,?)",
                       (key, now_iso(), from_last4, text[:160], "received"))
        return True
    except sqlite3.IntegrityError:
        return False


def log_user_login(user_id: str, result: str, name: str = "", role: str = "", ip: str = "") -> None:
    """User (campus member) sign-in history: who, when (UTC), success/failure. Never stores passwords."""
    conn().execute("INSERT INTO user_logins (at, user_id, name, role, result, ip) VALUES (?,?,?,?,?,?)",
                   (now_iso(), (user_id or "")[:120], name[:120], role, result, ip[:64]))


def user_logins(limit: int = 200) -> List[Dict]:
    return [dict(r) for r in conn().execute(
        "SELECT at, user_id, name, role, result, ip FROM user_logins ORDER BY id DESC LIMIT ?", (limit,))]


def add_link(token_hash: str, ref: str, expires_at: float) -> None:
    conn().execute("INSERT INTO approval_links (token_hash, ref, created_at, expires_at) VALUES (?,?,?,?)",
                   (token_hash, ref, now_iso(), expires_at))


def get_link(token_hash: str) -> Optional[Dict]:
    return _row(conn().execute("SELECT * FROM approval_links WHERE token_hash=?", (token_hash,)).fetchone())


def use_link(token_hash: str) -> None:
    conn().execute("UPDATE approval_links SET used_at=? WHERE token_hash=? AND used_at IS NULL", (now_iso(), token_hash))


def set_inbound_result(key: str, result: str) -> None:
    conn().execute("UPDATE inbound SET result=? WHERE key=?", (result, key))
