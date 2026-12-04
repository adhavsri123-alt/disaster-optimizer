"""
alerts/sms.py
-------------
SMS emergency alerts through the Traccar SMS Gateway Android app.

Configuration is read from the project's .env file (never commit it):

  ALERT_PHONES          comma-separated recipients in +<country><number> form
  TRACCAR_SMS_URL       local gateway URL shown in the app, e.g. http://<phone-ip>:8082/
  TRACCAR_SMS_TOKEN     token shown in the app (local mode)
  TRACCAR_CLOUD_TOKEN   optional token for the Traccar cloud service
  SMS_PROVIDER          optional: traccar_local | traccar_cloud | dryrun
                        (default: traccar_local if TRACCAR_SMS_TOKEN is set, else dryrun)
  REPORT_ADMIN_LAST4    last 4 digits of the report approver's number (reports/service.py). That number only
                        receives approval requests, so it is left out of the general incident alerts below.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Dict, List, Tuple

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

ENV_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
CLOUD_URL = "https://www.traccar.org/sms/"
TIMEOUT_S = 10
DEDUP_WINDOW_S = 5 * 60
MAX_PER_HOUR = 30

_lock = threading.Lock()
_recent: Dict[Tuple[str, str], float] = {}   # (location, type) -> last alert time
_sent_times: List[float] = []                # timestamps of SMS sent in the last hour


def _load_env() -> None:
    if load_dotenv is not None:
        load_dotenv(ENV_PATH, override=True)


def _config() -> Dict:
    _load_env()
    phones = [p.strip() for p in os.environ.get("ALERT_PHONES", "").split(",") if p.strip()]
    approver = "".join(ch for ch in os.environ.get("REPORT_ADMIN_LAST4", "") if ch.isdigit())
    if len(approver) == 4:   # the approver gets approval requests only, never general / dispatch alerts
        phones = [p for p in phones if not "".join(ch for ch in p if ch.isdigit()).endswith(approver)]
    local_token = os.environ.get("TRACCAR_SMS_TOKEN", "").strip()
    cloud_token = os.environ.get("TRACCAR_CLOUD_TOKEN", "").strip()
    provider = os.environ.get("SMS_PROVIDER", "").strip().lower()
    if not provider:
        provider = "traccar_local" if local_token else "dryrun"
    if provider == "traccar_cloud":
        url, token = CLOUD_URL, cloud_token
    else:
        url, token = os.environ.get("TRACCAR_SMS_URL", "").strip(), local_token
    return {"provider": provider, "phones": phones, "url": url, "token": token}


def status() -> Dict:
    """Non-secret summary for /api/health."""
    cfg = _config()
    return {
        "provider": cfg["provider"],
        "recipients": len(cfg["phones"]),
        "gateway_configured": bool(cfg["url"] and cfg["token"]),
    }


def _message(location: str, incident_type: str, severity, people) -> str:
    return (f"QDO EMERGENCY ALERT: {incident_type} at {location}. "
            f"Severity {severity}/5, {people} people affected. "
            f"Reported {time.strftime('%H:%M:%S')}.")


def _post(url: str, token: str, to: str, message: str) -> str:
    """POST one SMS to the gateway; returns "HTTP <status> <first 200 chars of the reply>" for diagnostics."""
    body = json.dumps({"to": to, "message": message}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": token})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        if resp.status >= 300:
            raise RuntimeError(f"gateway returned HTTP {resp.status}")
        reply = resp.read(200).decode("utf-8", "replace").strip()
        return f"HTTP {resp.status} {reply}".strip()


def _describe(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (401, 403):
            return f"token rejected by gateway (HTTP {exc.code})"
        return f"gateway returned HTTP {exc.code}"
    if isinstance(exc, urllib.error.URLError):
        return f"gateway unreachable ({exc.reason})"
    if isinstance(exc, TimeoutError):
        return "gateway unreachable (timed out)"
    return f"{type(exc).__name__}: {exc}"


def send_alert(location: str, incident_type: str, severity, people) -> Dict:
    """Send one alert SMS to every ALERT_PHONES recipient.

    Returns {sent, errors, skipped, dry_run}.
    """
    cfg = _config()
    result = {"sent": 0, "errors": [], "skipped": None, "dry_run": cfg["provider"] == "dryrun"}
    message = _message(location, incident_type, severity, people)
    now = time.time()

    with _lock:
        key = (str(location).lower(), str(incident_type).lower())
        last = _recent.get(key)
        if last is not None and now - last < DEDUP_WINDOW_S:
            result["skipped"] = f"duplicate: same location and type alerted {int(now - last)} s ago"
            return result
        _sent_times[:] = [t for t in _sent_times if now - t < 3600]
        if len(_sent_times) >= MAX_PER_HOUR:
            result["skipped"] = f"rate limit: {MAX_PER_HOUR} SMS per hour reached"
            return result
        if not cfg["phones"]:
            result["errors"].append("no recipients: ALERT_PHONES is empty")
            return result
        if result["dry_run"]:
            result["message"] = message
            _recent[key] = now
            return result
        if not cfg["url"] or not cfg["token"]:
            result["errors"].append(f"{cfg['provider']}: gateway URL or token missing in .env")
            return result
        _recent[key] = now

    for phone in cfg["phones"]:
        with _lock:
            if len(_sent_times) >= MAX_PER_HOUR:
                result["errors"].append(f"rate limit reached before sending to recipient {phone[-4:]}")
                break
        try:
            _post(cfg["url"], cfg["token"], phone, message)
            with _lock:
                _sent_times.append(time.time())
            result["sent"] += 1
        except Exception as exc:  # report every failure to the caller
            result["errors"].append(f"recipient ...{phone[-4:]}: {_describe(exc)}")

    if result["sent"] == 0:
        with _lock:   # allow an immediate retry after a total failure
            _recent.pop(key, None)
    return result


def send_text(to: str, message: str) -> Dict:
    """Send one SMS to one number through the configured gateway (same provider, client and hourly limit as
    send_alert). Returns {status: sent|dry_run|failed, detail}; with SMS_PROVIDER=dryrun nothing is sent."""
    cfg = _config()
    if cfg["provider"] == "dryrun":
        return {"status": "dry_run", "detail": "SMS_PROVIDER=dryrun: not sent"}
    if not cfg["url"] or not cfg["token"]:
        return {"status": "failed", "detail": f"{cfg['provider']}: gateway URL or token missing in .env"}
    now = time.time()
    with _lock:
        _sent_times[:] = [t for t in _sent_times if now - t < 3600]
        if len(_sent_times) >= MAX_PER_HOUR:
            return {"status": "failed", "detail": f"rate limit: {MAX_PER_HOUR} SMS per hour reached"}
    try:
        reply = _post(cfg["url"], cfg["token"], to, message)
    except Exception as exc:
        return {"status": "failed", "detail": _describe(exc)}
    with _lock:
        _sent_times.append(time.time())
    return {"status": "sent", "detail": reply[:120]}
