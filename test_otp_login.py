"""
test_otp_login.py
-----------------
Tests for the SMS OTP admin login (auth/otp.py, /api/auth/* in server.py).

No real SMS is ever sent: .env loading is disabled, SMS_PROVIDER is forced to dryrun, and the Traccar HTTP
client (alerts.sms._post) is replaced by a stub that fails the test if called. Accounts are fake.
"""

from __future__ import annotations

import json
import logging
import re
import types

import pytest
from fastapi.testclient import TestClient

import server
from alerts import sms
from auth import otp

ACCOUNT = {"email": "cmdr@example.test", "callsign": "tester01", "phone": "9000000001", "role": "Incident Commander"}
GOOD = {"email": "CMDR@example.test", "callsign": "Tester01", "phone": "+91 90000 00001"}
WRONG = {"email": "nobody@example.test", "callsign": "ghost", "phone": "9000000009"}


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def time(self):
        return self.t


@pytest.fixture
def env(monkeypatch, caplog):
    monkeypatch.setattr(sms, "_load_env", lambda: None)
    monkeypatch.setenv("SMS_PROVIDER", "dryrun")
    monkeypatch.setenv("OTP_DEV_ECHO", "1")
    monkeypatch.setenv("ADMIN_ACCOUNTS_JSON", json.dumps([ACCOUNT]))
    monkeypatch.setenv("OTP_SECRET", "test-secret")
    monkeypatch.delenv("OTP_RECIPIENT", raising=False)
    monkeypatch.setenv("OTP_ENABLED", "1")

    def no_real_sms(*a, **k):
        raise AssertionError("a real SMS would have been sent")
    monkeypatch.setattr(sms, "_post", no_real_sms)
    clock = Clock()
    monkeypatch.setattr(otp, "time", types.SimpleNamespace(time=clock.time))
    otp.reset_state()
    caplog.set_level(logging.WARNING, logger="qdo.auth")
    yield types.SimpleNamespace(client=TestClient(server.app), clock=clock, caplog=caplog)
    otp.reset_state()


def last_code(caplog) -> str:
    codes = re.findall(r"OTP for \S+: (\d{6})", caplog.text)
    assert codes, "dry run should echo the code when OTP_DEV_ECHO=1"
    return codes[-1]


def request(e, body=GOOD):
    return e.client.post("/api/auth/request-otp", json=body)


def verify(e, code, body=GOOD):
    return e.client.post("/api/auth/verify-otp", json={"email": body["email"], "callsign": body["callsign"], "otp": code})


def test_wrong_details_get_the_same_generic_response(env):
    good, bad = request(env), request(env, WRONG)
    assert good.status_code == bad.status_code == 200
    assert set(good.json()) == set(bad.json()) == {"ok", "masked_phone", "expires_in", "resend_in"}
    assert good.json()["masked_phone"] == "******0001"
    assert bad.json()["masked_phone"] == "******0009"
    # only the real account produced a code; neither response contains one
    assert len(re.findall(r"OTP for", env.caplog.text)) == 1
    code = last_code(env.caplog)
    assert code not in good.text and code not in bad.text
    # unknown details can be "verified" only to the same wrong-code answer
    r = verify(env, code, WRONG)
    assert r.status_code == 401 and r.json()["attempts_left"] == 4


def test_valid_code_logs_in_and_session_works(env):
    request(env)
    r = verify(env, last_code(env.caplog))
    assert r.status_code == 200
    body = r.json()
    assert body["callsign"] == "tester01" and body["token"]
    assert "phone" not in body and "email" not in body
    s = env.client.get("/api/auth/session", headers={"Authorization": f"Bearer {body['token']}"}).json()
    assert s["authenticated"] and s["callsign"] == "tester01"
    assert env.client.post("/api/alert", json={"location": "Block 1", "type": "Fire", "severity": 3, "people": 5},
                           headers={"Authorization": f"Bearer {body['token']}"}).status_code == 200


def test_wrong_code_reduces_attempts_left(env):
    request(env)
    code = last_code(env.caplog)
    bad = f"{(int(code) + 1) % 10**6:06d}"
    assert verify(env, bad).json()["attempts_left"] == 4
    assert verify(env, bad).json()["attempts_left"] == 3
    assert verify(env, code).status_code == 200      # the right code still works after mistakes


def test_expired_code_is_rejected(env):
    request(env)
    code = last_code(env.caplog)
    env.clock.t += otp.OTP_TTL_S + 1
    r = verify(env, code)
    assert r.status_code == 410 and r.json()["error"] == "expired"
    assert verify(env, code).json()["error"] == "no_code"   # deleted once expired


def test_code_works_only_once(env):
    request(env)
    code = last_code(env.caplog)
    assert verify(env, code).status_code == 200
    r = verify(env, code)
    assert r.status_code == 400 and r.json()["error"] == "no_code"


def test_resend_cooldown_is_60_seconds(env):
    assert request(env).status_code == 200
    env.clock.t += 30
    r = request(env)
    assert r.status_code == 429 and r.json()["error"] == "cooldown"
    assert 1 <= r.json()["retry_after"] <= 31 and r.headers["Retry-After"]
    env.clock.t += 31
    assert request(env).status_code == 200


def test_at_most_5_sends_per_15_minutes(env):
    for _ in range(5):
        assert request(env).status_code == 200
        env.clock.t += 61
    r = request(env)
    assert r.status_code == 429 and r.json()["error"] == "too_many"
    env.clock.t += otp.SEND_WINDOW_S
    assert request(env).status_code == 200


def test_lockout_after_5_wrong_codes(env):
    request(env)
    code = last_code(env.caplog)
    bad = f"{(int(code) + 1) % 10**6:06d}"
    for left in (4, 3, 2, 1):
        assert verify(env, bad).json()["attempts_left"] == left
    r = verify(env, bad)
    assert r.status_code == 423 and r.json()["error"] == "locked"
    # the code is gone and new codes are refused until the lockout ends
    assert verify(env, code).status_code == 423
    assert request(env).status_code == 423
    env.clock.t += otp.LOCKOUT_S + 1
    assert request(env).status_code == 200


def test_protected_endpoints_need_a_session(env):
    alert = {"location": "Block 1", "type": "Fire", "severity": 3, "people": 5}
    inject = {"scenario": "alpha", "location_id": "x", "emergency_type": "fire", "severity": 3, "people_affected": 5}
    assert env.client.post("/api/alert", json=alert).status_code == 401
    assert env.client.post("/api/inject", json=inject).status_code == 401
    assert env.client.post("/api/alert", json=alert, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert env.client.get("/api/auth/session").json() == {"authenticated": False}


def test_logout_and_session_expiry(env):
    request(env)
    token = verify(env, last_code(env.caplog)).json()["token"]
    h = {"Authorization": f"Bearer {token}"}
    assert env.client.get("/api/auth/session", headers=h).json()["authenticated"]
    env.client.post("/api/auth/logout", headers=h)
    assert not env.client.get("/api/auth/session", headers=h).json()["authenticated"]
    env.clock.t += 61
    request(env)
    token = verify(env, last_code(env.caplog)).json()["token"]
    env.clock.t += otp.SESSION_TTL_S + 1
    assert not env.client.get("/api/auth/session", headers={"Authorization": f"Bearer {token}"}).json()["authenticated"]


def test_no_code_logged_without_dev_echo(env, monkeypatch):
    monkeypatch.setenv("OTP_DEV_ECHO", "0")
    env.caplog.clear()
    assert request(env).status_code == 200
    assert "OTP for" not in env.caplog.text and not re.search(r"\b\d{6}\b", env.caplog.text)


def test_sms_failure_returns_502_without_secrets(env, monkeypatch):
    monkeypatch.setenv("SMS_PROVIDER", "traccar_local")
    monkeypatch.setenv("TRACCAR_SMS_URL", "http://10.9.8.7:8082/")
    monkeypatch.setenv("TRACCAR_SMS_TOKEN", "secret-token-xyz")

    def down(url, token, to, message):
        raise RuntimeError(f"cannot reach {url} with {token}")
    monkeypatch.setattr(sms, "_post", down)
    r = request(env)
    assert r.status_code == 502 and r.json()["error"] == "sms_failed"
    assert "10.9.8.7" not in r.text and "secret-token-xyz" not in r.text
    assert "10.9.8.7" not in env.caplog.text and "secret-token-xyz" not in env.caplog.text
    assert verify(env, "123456").json()["error"] == "no_code"   # the failed code was invalidated
    # a retry is allowed straight away (no cooldown after a failed send)
    monkeypatch.setattr(sms, "_post", lambda *a: None)
    assert request(env).status_code == 200


def test_fixed_recipient_gets_every_code(env, monkeypatch):
    monkeypatch.setenv("OTP_RECIPIENT", "+919000000077")
    monkeypatch.setenv("SMS_PROVIDER", "traccar_local")
    monkeypatch.setenv("TRACCAR_SMS_URL", "http://gw.test/")
    monkeypatch.setenv("TRACCAR_SMS_TOKEN", "t")
    sent = []
    monkeypatch.setattr(sms, "_post", lambda url, token, to, message: sent.append((to, message)))
    good, bad = request(env), request(env, WRONG)
    assert [t for t, _ in sent] == ["+919000000077"]          # only the real account sends, to the fixed number
    assert good.json()["masked_phone"] == bad.json()["masked_phone"] == "******0077"
    code = re.search(r"(\d{6})", sent[0][1]).group(1)
    assert verify(env, code).status_code == 200


def test_recipient_number_is_accepted_in_the_phone_field(env, monkeypatch):
    monkeypatch.setenv("OTP_RECIPIENT", "+919000000077")
    body = {**GOOD, "phone": "9000000077"}
    assert request(env, body).status_code == 200
    assert "did not match" not in env.caplog.text
    assert verify(env, last_code(env.caplog), body).status_code == 200


def test_mismatch_reason_is_logged_without_values(env):
    request(env, {**GOOD, "callsign": "wrong-callsign"})
    assert "callsign does not belong" in env.caplog.text
    assert "wrong-callsign" not in env.caplog.text and "example.test" not in env.caplog.text


def test_switched_off_signs_in_with_details_only(env, monkeypatch):
    monkeypatch.setenv("OTP_ENABLED", "0")
    assert env.client.get("/api/auth/mode").json() == {"otp": False}
    assert request(env).json()["error"] == "otp_disabled"            # no SMS while switched off
    assert "OTP for" not in env.caplog.text
    r = env.client.post("/api/auth/login", json=GOOD)
    assert r.status_code == 200 and r.json()["callsign"] == "tester01"
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert env.client.get("/api/auth/session", headers=h).json()["authenticated"]
    bad = env.client.post("/api/auth/login", json=WRONG)
    assert bad.status_code == 401 and bad.json()["error"] == "invalid_details"


def test_direct_login_is_refused_while_otp_is_on(env):
    assert env.client.get("/api/auth/mode").json() == {"otp": True}
    r = env.client.post("/api/auth/login", json=GOOD)
    assert r.status_code == 409 and r.json()["error"] == "otp_required"


def test_direct_login_limits_failed_attempts(env, monkeypatch):
    monkeypatch.setenv("OTP_ENABLED", "0")
    for _ in range(5):
        assert env.client.post("/api/auth/login", json=WRONG).status_code == 401
    assert env.client.post("/api/auth/login", json=GOOD).status_code == 429
