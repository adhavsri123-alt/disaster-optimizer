"""
test_reports.py
---------------
Tests for student/staff incident reports with SMS approval (reports/, /api/reports*, /api/sms/inbound).

No real SMS is ever sent: .env loading is disabled, every number is fake, and the gateway HTTP client
(alerts.sms._post) is replaced by a recorder. The database is a temporary file.
"""

from __future__ import annotations

import json
import types

import pytest
from fastapi.testclient import TestClient

import server
from alerts import sms
from auth import otp
from reports import accounts, service, store

APPROVER = "+919000006115"
NOTIFY = "+919000009740"
SECRET = "test-webhook-secret"
ADMIN = {"email": "cmdr@example.test", "callsign": "tester01", "phone": "9000005304", "role": "Incident Commander"}


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setattr(sms, "_load_env", lambda: None)
    for k, v in {
        "SMS_PROVIDER": "traccar_local", "TRACCAR_SMS_URL": "http://gw.test/", "TRACCAR_SMS_TOKEN": "t",
        "ALERT_PHONES": f"{APPROVER},{NOTIFY}", "REPORT_ADMIN_LAST4": "6115", "REPORT_NOTIFY_LAST4": "9740",
        "REPORT_APPROVAL_ROLES": "student", "SMS_WEBHOOK_SECRET": SECRET, "OTP_ENABLED": "0",
        "ADMIN_ACCOUNTS_JSON": json.dumps([ADMIN]), "REPORTS_DB_PATH": str(tmp_path / "reports.db"),
        "REPORTER_ACCOUNTS_JSON": json.dumps([
            {"id": "1DS22CS001", "name": "Test Student", "role": "student",
             "password_hash": accounts.hash_password("student-pass", 1000)},
            {"id": "STAFF042", "name": "Test Staff", "role": "staff",
             "password_hash": accounts.hash_password("staff-pass", 1000)},
            {"id": "USER007", "name": "Test User", "role": "user",
             "password_hash": accounts.hash_password("user-pass", 1000)},
            {"id": "OLD001", "role": "student", "active": False,
             "password_hash": accounts.hash_password("old-pass", 1000)}]),
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("OTP_RECIPIENT", raising=False)
    monkeypatch.delenv("REPORT_APPROVAL_BASE_URL", raising=False)
    sent = []
    monkeypatch.setattr(sms, "_post", lambda url, token, to, message: sent.append((to, message)) or "HTTP 200 ok")
    sms._recent.clear(); sms._sent_times.clear()
    accounts.reset_state(); otp.reset_state(); store.close()
    yield types.SimpleNamespace(client=TestClient(server.app), sent=sent)
    store.close(); accounts.reset_state(); otp.reset_state()


def login(e, uid="1DS22CS001", pw="student-pass"):
    r = e.client.post("/api/reporter/login", json={"id": uid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def admin(e):
    r = e.client.post("/api/auth/login", json={"email": ADMIN["email"], "callsign": ADMIN["callsign"], "phone": ADMIN["phone"]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def report(e, h, **kw):
    body = {"location": "Block 17", "type": "Fire", "severity": 4, "people": 12, "description": "smoke", **kw}
    r = e.client.post("/api/reports", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def reply(e, text, sender=APPROVER, msg_id=None, secret=SECRET):
    body = {"from": sender, "message": text}
    if msg_id:
        body["id"] = msg_id
    return e.client.post("/api/sms/inbound", json=body, headers={"X-QDO-Webhook-Secret": secret} if secret else {})


def to(e, number):
    return [m for t, m in e.sent if t == number]


def test_student_report_is_pending_and_only_asks_the_approver(env):
    out = report(env, login(env))
    ref = out["report"]["ref"]
    assert out["report"]["status"] == "pending_approval" and out["report"]["status_label"] == "Pending approval"
    assert len(to(env, APPROVER)) == 1 and ref in to(env, APPROVER)[0] and f"YES {ref}" in to(env, APPROVER)[0]
    assert to(env, NOTIFY) == []                                             # 9740 hears nothing until approval
    assert not any("EMERGENCY ALERT" in m for _, m in env.sent)          # no dispatch before approval
    assert out["sms"] == {"approval_request": "sent"}


def test_yes_approves_once_and_dispatches_only_to_the_notify_number(env):
    ref = report(env, login(env))["report"]["ref"]
    env.sent.clear()
    r = reply(env, f"yes {ref}", msg_id="m1")
    assert r.json()["result"] == "approved"
    assert len(to(env, NOTIFY)) == 1 and "EMERGENCY ALERT" in to(env, NOTIFY)[0] and ref in to(env, NOTIFY)[0]
    assert to(env, APPROVER) == []                                           # approver never gets dispatch alerts
    assert reply(env, f"YES {ref}", msg_id="m1").json()["result"] == "duplicate_delivery"
    assert reply(env, f"YES {ref}", msg_id="m2").json()["result"] == "already_decided"
    assert reply(env, f"NO {ref}", msg_id="m3").json()["result"] == "already_decided"
    assert len(env.sent) == 1                                                # still exactly one dispatch
    view = service.admin_view(ref)
    actions = [a["action"] for a in view["audit"]]
    assert actions.count("approved") == 1 and actions.count("duplicate_decision_ignored") == 2
    assert view["status"] == "approved" and view["decision_channel"] == "sms" and view["decided_by"] == "approver:6115"
    assert [s["purpose"] for s in view["sms"]] == ["approval_request", "dispatch_alert"]


def test_no_rejects_without_dispatch(env):
    ref = report(env, login(env))["report"]["ref"]
    env.sent.clear()
    assert reply(env, f"NO {ref}").json()["result"] == "rejected"
    assert env.sent == [] and store.get_report(ref)["status"] == "rejected"


def test_replies_from_other_numbers_or_without_the_secret_are_refused(env):
    ref = report(env, login(env))["report"]["ref"]
    env.sent.clear()
    assert reply(env, f"YES {ref}", sender=NOTIFY).json()["result"] == "ignored_sender"
    assert reply(env, f"YES {ref}", secret="wrong").status_code == 401
    assert reply(env, f"YES {ref}", secret=None).status_code == 401
    assert reply(env, "approve it please").json()["result"] == "unrecognized"
    assert store.get_report(ref)["status"] == "pending_approval" and env.sent == []


def test_webhook_is_off_without_a_secret(env, monkeypatch):
    monkeypatch.delenv("SMS_WEBHOOK_SECRET")
    assert reply(env, "YES INC-00001").status_code == 503


def test_every_user_report_needs_approval_even_if_roles_env_is_narrow(env):
    for uid, pw in (("STAFF042", "staff-pass"), ("USER007", "user-pass")):
        out = report(env, login(env, uid, pw))
        assert out["report"]["status"] == "pending_approval" and out["sms"] == {"approval_request": "sent"}
    assert to(env, NOTIFY) == [] and len(to(env, APPROVER)) == 2


def test_admin_report_dispatches_directly_to_notify_only(env):
    out = report(env, admin(env), location="Auditorium")
    assert out["report"]["status"] == "approved" and out["sms"] == {"dispatch_alert": "sent"}
    assert len(to(env, NOTIFY)) == 1 and "EMERGENCY ALERT" in to(env, NOTIFY)[0] and to(env, APPROVER) == []


def test_dashboard_alert_skips_the_approver_and_is_logged(env):
    r = env.client.post("/api/alert", json={"location": "Block 22", "type": "Medical", "severity": 3, "people": 4},
                        headers=admin(env))
    assert r.status_code == 200 and r.json()["sent"] == 1
    assert [t for t, _ in env.sent] == [NOTIFY]
    rows = store.list_reports()
    assert rows[0]["source"] == "dashboard" and rows[0]["reporter_role"] == "admin"


def test_ambiguous_number_is_not_guessed(env, monkeypatch):
    monkeypatch.setenv("ALERT_PHONES", f"{APPROVER},{NOTIFY},+919111116115")
    out = report(env, login(env))
    assert out["sms"]["approval_request"] == "failed" and to(env, APPROVER) == []
    log = service.admin_view(out["report"]["ref"])["sms"][0]
    assert log["status"] == "failed" and "more than one" in log["detail"]


def test_access_control_and_review(env):
    h = login(env)
    ref = report(env, h)["report"]["ref"]
    assert env.client.get("/api/admin/reports", headers=h).status_code == 401      # reporter is not an admin
    assert env.client.post("/api/reports", json={"location": "x", "type": "Fire"}).status_code == 401
    mine = env.client.get("/api/reports/mine", headers=h).json()["reports"]
    assert [m["ref"] for m in mine] == [ref] and "reporter_id" not in mine[0]
    ah = admin(env)
    rows = env.client.get("/api/admin/reports?status=pending_approval", headers=ah).json()["reports"]
    assert rows[0]["ref"] == ref and rows[0]["reporter_id"] == "1DS22CS001"
    r = env.client.post(f"/api/admin/reports/{ref}/decision", json={"decision": "reject", "note": "false alarm"}, headers=ah)
    assert r.json()["result"] == "rejected"
    assert env.client.post(f"/api/admin/reports/{ref}/decision", json={"decision": "approve"}, headers=ah).status_code == 409


def test_sign_in_rules(env):
    assert env.client.post("/api/reporter/login", json={"id": "1DS22CS001", "password": "nope"}).status_code == 401
    assert env.client.post("/api/reporter/login", json={"id": "OLD001", "password": "old-pass"}).status_code == 401
    for _ in range(4):
        env.client.post("/api/reporter/login", json={"id": "1DS22CS001", "password": "nope"})
    assert env.client.post("/api/reporter/login", json={"id": "1DS22CS001", "password": "student-pass"}).status_code == 429


def test_bad_report_input_is_rejected(env):
    h = login(env)
    r = env.client.post("/api/reports", json={"location": "Block 17", "type": "Alien", "severity": 3, "people": 1}, headers=h)
    assert r.status_code == 400 and env.sent == []


def test_dry_run_sends_nothing(env, monkeypatch):
    monkeypatch.setenv("SMS_PROVIDER", "dryrun")
    out = report(env, login(env))
    assert out["sms"] == {"approval_request": "dry_run"} and env.sent == []


def _link_token(env, monkeypatch):
    monkeypatch.setenv("REPORT_APPROVAL_BASE_URL", "http://192.0.2.10:8001/")
    ref = report(env, login(env))["report"]["ref"]
    msg = to(env, APPROVER)[0]
    assert "Approve/reject: http://192.0.2.10:8001/a/" in msg and ref in msg and to(env, NOTIFY) == []
    return ref, msg.rsplit("/a/", 1)[1]


def test_link_approve_sends_one_alert_to_notify_only(env, monkeypatch):
    ref, tok = _link_token(env, monkeypatch)
    env.sent.clear()
    page = env.client.get(f"/a/{tok}")
    assert page.status_code == 200 and "Approve" in page.text and ref in page.text
    assert env.sent == [] and store.get_report(ref)["status"] == "pending_approval"   # opening the link decides nothing
    r = env.client.post(f"/a/{tok}", data={"decision": "approve"})
    assert r.status_code == 200 and "alert has been sent" in r.text
    assert len(to(env, NOTIFY)) == 1 and "EMERGENCY ALERT" in to(env, NOTIFY)[0] and to(env, APPROVER) == []
    again = env.client.post(f"/a/{tok}", data={"decision": "reject"})
    assert "already been decided" in again.text and len(env.sent) == 1
    view = service.admin_view(ref)
    assert view["status"] == "approved" and view["decision_channel"] == "sms_link" and view["decided_by"] == "approver:6115"


def test_link_reject_invalid_and_expired(env, monkeypatch):
    ref, tok = _link_token(env, monkeypatch)
    env.sent.clear()
    assert env.client.get("/a/not-a-real-token-123").status_code == 404
    assert "Rejected" in env.client.post(f"/a/{tok}", data={"decision": "reject"}).text
    assert env.sent == [] and store.get_report(ref)["status"] == "rejected"
    env.sent.clear()
    ref2 = report(env, login(env))["report"]["ref"]
    tok2 = to(env, APPROVER)[0].rsplit("/a/", 1)[1]
    monkeypatch.setattr(service.time, "time", lambda: 9e12)                          # far future: link expired
    assert "expired" in env.client.post(f"/a/{tok2}", data={"decision": "approve"}).text
    assert store.get_report(ref2)["status"] == "pending_approval" and to(env, NOTIFY) == []


def test_user_sign_ins_are_saved_and_only_admins_can_read_them(env):
    env.client.post("/api/reporter/login", json={"id": "1DS22CS001", "password": "wrong"})
    h = login(env)
    admin(env)                                                                       # admin sign-ins are not recorded here
    rows = store.user_logins()
    assert [(x["user_id"], x["result"]) for x in rows] == [("1DS22CS001", "success"), ("1DS22CS001", "failed")]
    assert rows[0]["at"].endswith("+00:00") and rows[0]["name"] == "Test Student"
    assert not any("pass" in json.dumps(x) for x in rows)                            # no passwords stored
    assert env.client.get("/api/admin/user-logins", headers=h).status_code == 401
    assert len(env.client.get("/api/admin/user-logins", headers=admin(env)).json()["logins"]) == 2


def test_approval_sms_names_the_reporter_and_time(env):
    out = report(env, login(env))
    msg = to(env, APPROVER)[0]
    assert "Reported by 1DS22CS001 on " in msg and msg.count(" IST") == 1
    assert service.ist(store.get_report(out["report"]["ref"])["created_at"]) in msg


def test_dispatch_sms_names_the_reporter_and_time(env):
    ref = report(env, login(env))["report"]["ref"]
    env.sent.clear()
    assert reply(env, f"YES {ref}").json()["result"] == "approved"
    msg = to(env, NOTIFY)[0]
    assert "EMERGENCY ALERT" in msg and "Reported by 1DS22CS001 (student) on " in msg
    assert service.ist(store.get_report(ref)["created_at"]) in msg
