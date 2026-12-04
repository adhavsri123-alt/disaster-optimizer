"""
server.py
---------
FastAPI REST API that bridges the QDO Python backend to the Three.js frontend.

Endpoints:
  GET  /api/locations        – Campus locations + edges (for map data)
  GET  /api/scenarios        – List of available scenarios
  POST /api/solve            – Run Greedy and/or QUBO solver on a given scenario
  POST /api/inject           – Inject a dynamic emergency into a running simulation
  GET  /api/health           – Health check
  POST /api/auth/request-otp – Text a login code to a registered admin (auth/otp.py)
  POST /api/auth/verify-otp  – Check the code and issue a bearer session token
  GET  /api/auth/mode        – {otp: bool}; POST /api/auth/login – details-only sign-in while OTP_ENABLED=0
  GET  /api/auth/session     – Current session;  POST /api/auth/logout – end it
  POST /api/alert, /api/inject require an admin session (Authorization: Bearer <token>)
  Incident reports (reports/):
  POST /api/reporter/login | GET /api/reporter/session | POST /api/reporter/logout – student/staff sign-in
  POST /api/reports              – submit a report (student/staff token, or admin token)
  GET  /api/reports/mine         – the signed-in reporter's own reports
  GET  /api/admin/reports[/{id}] – admin review of reports with audit and SMS history; GET /api/admin/audit
  POST /api/admin/reports/{id}/decision – admin approve / reject from the review page
  GET/POST /a/{token}             – one-time Approve/Reject page linked from the approver's SMS
  POST /api/sms/inbound          – SMS-forwarder webhook (X-QDO-Webhook-Secret) for "YES <ID>" / "NO <ID>"
  GET  /report, /reports/review  – report form and admin review pages

Run:
    uvicorn server:app --reload --port 8000
"""

from __future__ import annotations

import html
import json
import logging
import math
import os
import time
from urllib.parse import parse_qs
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# ── Backend imports ────────────────────────────────────────────────────────
from data.campus import LOCATIONS, _EDGES
from data.scenarios import (
    DEFAULT_RESOURCES,
    SCENARIO_REGISTRY,
    Emergency,
    ResourcePool,
    Scenario,
)
from simulation.simulation import SimulationState, create_simulation
from optimization.baseline import GreedyBaselineSolver
from optimization.solver import AllocationPlan
from utils.explainability import generate_allocation_explanations
from alerts import sms as sms_alerts
from auth import otp as admin_otp
from reports import accounts as reporter_accounts
from reports import service as report_service
from reports import store as report_store

try:
    from optimization.qubo import QUBOSolver
    QUBO_AVAILABLE = True
except ImportError:
    QUBO_AVAILABLE = False

# ── App setup ──────────────────────────────────────────────────────────────
app = FastAPI(
    title="QDO Backend API",
    description="Quantum Disaster Resource Optimizer – REST bridge for Three.js frontend",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ═══════════════════════════════════════════════════════════════════════════
# Request / Response schemas
# ═══════════════════════════════════════════════════════════════════════════

class SolveRequest(BaseModel):
    scenario: str = "alpha"          # "alpha" | "beta" | "gamma" | "stress"
    solver: str = "both"             # "greedy" | "qubo" | "both"
    seed: int = 42
    qubo_reads: int = 300            # SA sweeps / reads (passed to QUBOSolver)
    # Resource pool overrides (optional)
    ambulances: Optional[int] = None
    rescue_teams: Optional[int] = None
    medical_supplies: Optional[int] = None
    medical_personnel: Optional[int] = None


class OtpRequest(BaseModel):
    email: str = ""
    callsign: str = ""
    phone: str = ""


class OtpVerify(BaseModel):
    email: str = ""
    callsign: str = ""
    otp: str = ""


class AlertRequest(BaseModel):
    location: str
    type: str
    severity: int = 3
    people: int = 0


class ReporterLogin(BaseModel):
    id: str = ""
    password: str = ""


class ReportSubmit(BaseModel):
    location: str = ""
    type: str = ""
    severity: int = 3
    people: int = 0
    description: str = ""


class ReportDecision(BaseModel):
    decision: str = ""      # "approve" | "reject"
    note: str = ""


class InjectRequest(BaseModel):
    scenario: str = "alpha"
    location_id: str = "cafeteria"
    emergency_type: str = "fire"
    severity: int = 8
    people_affected: int = 20
    ambulances_required: int = 2
    rescue_teams_required: int = 1
    medical_supplies_required: int = 15
    medical_personnel_required: int = 3
    seed: int = 42


# ═══════════════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════════════

def _safe_float(v: float) -> Any:
    """Convert inf/nan to null-safe JSON value."""
    if v is None:
        return None
    if math.isinf(v) or math.isnan(v):
        return None
    return round(v, 4)


def _plan_to_dict(plan: AllocationPlan, state: SimulationState) -> Dict:
    """Serialize an AllocationPlan into a JSON-serialisable dict."""
    allocations = {}
    for em_id, rec in plan.allocations.items():
        allocations[em_id] = {
            "ambulances_assigned":       rec.ambulances_assigned,
            "rescue_teams_assigned":     rec.rescue_teams_assigned,
            "medical_supplies_assigned": rec.medical_supplies_assigned,
            "medical_personnel_assigned":rec.medical_personnel_assigned,
            "estimated_arrival_minutes": _safe_float(rec.estimated_arrival_minutes),
        }

    metrics = {}
    for k, v in plan.metrics.items():
        if isinstance(v, float):
            metrics[k] = _safe_float(v)
        elif isinstance(v, dict):
            # nested dicts (per_emergency_*, resource_utilisation)
            metrics[k] = {
                ik: (_safe_float(iv) if isinstance(iv, float) else iv)
                for ik, iv in v.items()
            }
        else:
            metrics[k] = v

    explanations = plan.explanations or {}

    solver_meta = {}
    for k, v in plan.solver_metadata.items():
        solver_meta[k] = _safe_float(v) if isinstance(v, float) else v

    return {
        "solver_name": plan.solver_name,
        "allocations": allocations,
        "metrics": metrics,
        "solver_metadata": solver_meta,
        "explanations": explanations,
    }


def _emergency_to_dict(em: Emergency) -> Dict:
    loc = LOCATIONS.get(em.location_id)
    return {
        "id": em.id,
        "location_id": em.location_id,
        "location_name": loc.name if loc else em.location_id,
        "location_x": loc.x if loc else 0,
        "location_y": loc.y if loc else 0,
        "emergency_type": em.emergency_type,
        "type_label": em.type_label,
        "severity": em.severity,
        "people_affected": em.people_affected,
        "ambulances_required": em.ambulances_required,
        "rescue_teams_required": em.rescue_teams_required,
        "medical_supplies_required": em.medical_supplies_required,
        "medical_personnel_required": em.medical_personnel_required,
        "description": em.description,
        "priority_score": round(em.priority_score, 3),
    }


# ═══════════════════════════════════════════════════════════════════════════
# Endpoints
# ═══════════════════════════════════════════════════════════════════════════

# ── Admin OTP login (auth/otp.py) ─────────────────────────────────────────────────────────────────

def _bearer(request: Request) -> Optional[str]:
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else None


def require_admin(request: Request) -> Dict[str, Any]:
    """Dependency for admin-only endpoints: a valid session token or 401."""
    sess = admin_otp.get_session(_bearer(request))
    if not sess:
        raise HTTPException(status_code=401, detail="Admin sign-in required")
    return sess


def _otp_error(exc: "admin_otp.OtpError") -> JSONResponse:
    headers = {"Retry-After": str(exc.data["retry_after"])} if "retry_after" in exc.data else None
    return JSONResponse(status_code=exc.status, content=exc.payload(), headers=headers)


@app.post("/api/auth/request-otp")
def auth_request_otp(req: OtpRequest, request: Request):
    ip = request.client.host if request.client else ""
    try:
        return admin_otp.request_otp(req.email, req.callsign, req.phone, ip)
    except admin_otp.OtpError as exc:
        return _otp_error(exc)


@app.get("/api/auth/mode")
def auth_mode():
    """Whether sign-in needs an SMS code (OTP_ENABLED in .env)."""
    return {"otp": admin_otp.enabled()}


@app.post("/api/auth/login")
def auth_direct_login(req: OtpRequest, request: Request):
    """Sign-in with details only; available only while OTP_ENABLED=0."""
    ip = request.client.host if request.client else ""
    try:
        return admin_otp.direct_login(req.email, req.callsign, req.phone, ip)
    except admin_otp.OtpError as exc:
        return _otp_error(exc)


@app.post("/api/auth/verify-otp")
def auth_verify_otp(req: OtpVerify):
    try:
        return admin_otp.verify_otp(req.email, req.callsign, req.otp)
    except admin_otp.OtpError as exc:
        return _otp_error(exc)


@app.get("/api/auth/session")
def auth_session(request: Request):
    sess = admin_otp.get_session(_bearer(request))
    if not sess:
        return {"authenticated": False}
    return {"authenticated": True, "callsign": sess["callsign"], "role": sess["role"],
            "expires_at": int(sess["expires"])}


@app.post("/api/auth/logout")
def auth_logout(request: Request):
    admin_otp.logout(_bearer(request))
    return {"ok": True}


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "qubo_available": QUBO_AVAILABLE,
        "locations": len(LOCATIONS),
        "scenarios": list(SCENARIO_REGISTRY.keys()),
        "sms_alerts": sms_alerts.status(),
        "admin_login": {"otp": admin_otp.enabled(), "accounts_configured": admin_otp.configured()},
        "reports": {**report_service.config_status(), "reporter_accounts": reporter_accounts.configured()},
    }


@app.post("/api/alert")
def send_sms_alert(req: AlertRequest, _admin: Dict[str, Any] = Depends(require_admin)):
    """Send an SMS alert for a newly reported incident (see alerts/sms.py), and log it in the reports database."""
    result = sms_alerts.send_alert(req.location, req.type, req.severity, req.people)
    try:
        report_service.record_dashboard_alert(_admin, req.location, req.type, req.severity, req.people, result)
    except Exception:   # logging must never block the alert itself
        logging.getLogger("qdo.reports").exception("could not log dashboard alert")
    return result


# ── Incident reports (reports/) ────────────────────────────────────────────────────────────────────

_PAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pages")


@app.get("/report", include_in_schema=False)
def report_page():
    return FileResponse(_PAGES + "/report.html", media_type="text/html")


@app.get("/reports/review", include_in_schema=False)
def report_review_page():
    return FileResponse(_PAGES + "/reports-review.html", media_type="text/html")


def require_reporter(request: Request) -> Dict[str, Any]:
    sess = reporter_accounts.get_session(_bearer(request))
    if not sess:
        raise HTTPException(status_code=401, detail="Student/staff sign-in required")
    return sess


def _err(exc) -> JSONResponse:
    headers = {"Retry-After": str(exc.data["retry_after"])} if getattr(exc, "data", {}).get("retry_after") else None
    return JSONResponse(status_code=exc.status, content=exc.payload(), headers=headers)


@app.post("/api/reporter/login")
def reporter_login(req: ReporterLogin, request: Request):
    ip = request.client.host if request.client else ""
    try:
        out = reporter_accounts.login(req.id, req.password, ip)
    except reporter_accounts.AccountError as exc:
        _log_user_login(req.id, {401: "failed", 429: "locked_out"}.get(exc.status, "rejected"), ip=ip)
        return _err(exc)
    _log_user_login(out["id"], "success", out.get("name", ""), out.get("role", ""), ip)
    return out


def _log_user_login(user_id: str, result: str, name: str = "", role: str = "", ip: str = "") -> None:
    try:
        report_store.log_user_login(user_id, result, name, role, ip)
    except Exception:  # sign-in must still work if the history write fails
        logging.getLogger("qdo.reports").exception("Could not record user sign-in")


@app.get("/api/reporter/session")
def reporter_session(request: Request):
    s = reporter_accounts.get_session(_bearer(request))
    return {"authenticated": True, "id": s["id"], "name": s["name"], "role": s["role"]} if s else {"authenticated": False}


@app.post("/api/reporter/logout")
def reporter_logout(request: Request):
    reporter_accounts.logout(_bearer(request))
    return {"ok": True}


@app.post("/api/reports")
def submit_report(req: ReportSubmit, request: Request):
    tok = _bearer(request)
    who = reporter_accounts.get_session(tok)
    if who:
        reporter = {"id": who["id"], "name": who["name"], "role": who["role"]}
    else:
        adm = admin_otp.get_session(tok)
        if not adm:
            raise HTTPException(status_code=401, detail="Sign-in required")
        reporter = {"id": adm["callsign"], "name": "", "role": "admin"}
    try:
        return report_service.submit(reporter, req.location, req.type, req.severity, req.people, req.description)
    except report_service.ReportError as exc:
        return _err(exc)


@app.get("/api/reports/mine")
def my_reports(who: Dict[str, Any] = Depends(require_reporter)):
    return {"reports": [report_service.public(r) for r in report_store.list_reports(reporter_id=who["id"])]}


@app.get("/api/admin/reports")
def admin_reports(status: Optional[str] = None, _admin: Dict[str, Any] = Depends(require_admin)):
    return {"reports": report_store.list_reports(status=status or None)}


@app.get("/api/admin/reports/{ref}")
def admin_report(ref: str, _admin: Dict[str, Any] = Depends(require_admin)):
    r = report_service.admin_view(ref.upper())
    if not r:
        raise HTTPException(status_code=404, detail="Unknown incident ID")
    return r


@app.get("/api/admin/audit")
def admin_audit(_admin: Dict[str, Any] = Depends(require_admin)):
    return {"audit": report_store.recent_audit()}


@app.get("/api/admin/user-logins")
def admin_user_logins(_admin: Dict[str, Any] = Depends(require_admin)):
    return {"logins": report_store.user_logins()}


@app.post("/api/admin/reports/{ref}/decision")
def admin_decide(ref: str, req: ReportDecision, admin: Dict[str, Any] = Depends(require_admin)):
    d = req.decision.strip().lower()
    if d not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="decision must be 'approve' or 'reject'")
    res = report_service.decide(ref.upper(), d == "approve", f"admin:{admin['callsign']}", "dashboard", req.note[:300])
    return res if res["ok"] else JSONResponse(status_code=409 if res["result"] == "already_decided" else 404, content=res)


@app.post("/api/sms/inbound")
async def sms_inbound(request: Request):
    """Webhook for an SMS forwarder on the gateway phone: approver replies "YES <ID>" / "NO <ID>"."""
    raw = await request.body()
    fields: Dict[str, Any] = {}
    ctype = request.headers.get("content-type", "")
    try:
        if "json" in ctype:
            data = json.loads(raw or b"{}")
            fields = data if isinstance(data, dict) else {}
        else:
            fields = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace")).items()}
    except ValueError:
        fields = {}
    status, body = report_service.handle_inbound(request.headers.get("x-qdo-webhook-secret", ""), fields)
    return JSONResponse(status_code=status, content=body)


# ── one-time Approve/Reject link texted to the approver (also reachable through run.py's LAN listener) ──
def _link_page(title: str, body: str, code: int = 200):
    from fastapi.responses import HTMLResponse
    page = ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'><meta name='robots' content='noindex'>"
            f"<title>QDO · {html.escape(title)}</title><style>:root{{color-scheme:dark}}body{{margin:0;font-family:system-ui,Arial,sans-serif;"
            "background:#0b1220;color:#e2e8f0;display:flex;justify-content:center;padding:24px 14px}}main{{max-width:440px;width:100%}}"
            ".card{{background:#111a2e;border:1px solid #1f2b44;border-radius:12px;padding:18px}}h1{{font-size:19px;margin:0 0 12px}}"
            ".kv{{display:grid;grid-template-columns:110px 1fr;gap:6px 10px;font-size:14px}}.kv b{{color:#94a3b8;font-weight:600}}"
            "form{{display:flex;gap:10px;margin-top:18px}}button{{flex:1;padding:14px;border:0;border-radius:9px;font-size:16px;"
            "font-weight:700;color:#fff;cursor:pointer}}.ap{{background:#16a34a}}.rj{{background:#52525b}}.msg{{font-size:15px;line-height:1.5}}"
            f"</style></head><body><main><div class='card'><h1>{html.escape(title)}</h1>{body}</div></main></body></html>")
    return HTMLResponse(page, status_code=code, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def _link_details(r: Dict[str, Any]) -> str:
    rows = [("Incident", r["ref"]), ("Type", r["type"]), ("Location", r["location"]),
            ("Severity", f"{r['severity']}/5"), ("People", r["people"]), ("Details", r.get("description") or "—"),
            ("Status", r["status_label"])]
    return "<div class='kv'>" + "".join(f"<b>{k}</b><span>{html.escape(str(v))}</span>" for k, v in rows) + "</div>"


_LINK_REASON = {"invalid": "This approval link is not valid.", "expired": "This approval link has expired.",
                "decided": "This incident has already been decided."}


@app.get("/a/{token}")
def approval_link_page(token: str):
    r, why = report_service.link_view(token)
    if why:
        return _link_page("Approval link", f"<p class='msg'>{_LINK_REASON.get(why, 'Unavailable.')}</p>"
                          + (_link_details(r) if r else ""), 404 if why == "invalid" else 200)
    return _link_page("Approve this incident?", _link_details(r) +
                      "<form method='post'><button class='ap' name='decision' value='approve'>Approve &amp; alert</button>"
                      "<button class='rj' name='decision' value='reject'>Reject</button></form>")


@app.post("/a/{token}")
async def approval_link_decide(token: str, request: Request):
    fields = parse_qs((await request.body())[:2048].decode("utf-8", "replace"))
    decision = (fields.get("decision") or [""])[0]
    if decision not in ("approve", "reject"):
        return _link_page("Approval link", "<p class='msg'>Choose Approve or Reject.</p>", 400)
    out = report_service.link_decide(token, decision == "approve")
    if not out.get("ok"):
        why = out.get("result", "invalid")
        r = out.get("report")
        return _link_page("Approval link", f"<p class='msg'>{_LINK_REASON.get(why, 'Already decided.')}</p>"
                          + (_link_details(r) if r else ""), 404 if why == "invalid" else 200)
    if decision == "approve":
        sent = out.get("dispatch_alert") in ("sent", "dry_run")
        msg = "Approved. The incident alert has been sent." if sent else "Approved, but the alert SMS failed; it is logged for review."
    else:
        msg = "Rejected. No alert was sent."
    return _link_page("Done", f"<p class='msg'>{msg}</p>" + _link_details(out["report"]))


@app.get("/api/locations")
def get_locations():
    """Return campus nodes and road edges for the frontend mini-map overlay."""
    nodes = [
        {
            "id": loc.id,
            "name": loc.name,
            "x": loc.x,
            "y": loc.y,
            "description": loc.description,
            "tags": loc.tags,
        }
        for loc in LOCATIONS.values()
    ]
    edges = [
        {"from": u, "to": v, "distance_m": d}
        for u, v, d in _EDGES
    ]
    return {"nodes": nodes, "edges": edges}


@app.get("/api/scenarios")
def list_scenarios():
    """Return metadata for all available scenarios."""
    result = []
    for key, fn in SCENARIO_REGISTRY.items():
        sc: Scenario = fn()
        result.append({
            "key": key.upper(),
            "name": sc.name,
            "description": sc.description,
            "num_emergencies": len(sc.emergencies),
            "blocked_routes": sc.blocked_routes,
            "emergencies": [_emergency_to_dict(e) for e in sc.emergencies],
        })
    return result


@app.post("/api/solve")
def solve(req: SolveRequest):
    """
    Run one or both solvers on the requested scenario.

    Returns:
      {
        scenario: {...},
        emergencies: [...],
        greedy: { allocations, metrics, solver_metadata, explanations },  # if requested
        qubo:   { allocations, metrics, solver_metadata, explanations },  # if requested & available
        resource_capacity: {...},
        blocked_routes: [...],
      }
    """
    key = req.scenario.lower()
    if key not in SCENARIO_REGISTRY:
        raise HTTPException(status_code=400, detail=f"Unknown scenario '{req.scenario}'")

    sc: Scenario = SCENARIO_REGISTRY[key](seed=req.seed)

    # Build resource pool (with optional frontend overrides)
    res_pool = ResourcePool(
        ambulances=       req.ambulances        or DEFAULT_RESOURCES.ambulances,
        rescue_teams=     req.rescue_teams      or DEFAULT_RESOURCES.rescue_teams,
        medical_supplies= req.medical_supplies  or DEFAULT_RESOURCES.medical_supplies,
        medical_personnel=req.medical_personnel or DEFAULT_RESOURCES.medical_personnel,
    )

    result: Dict[str, Any] = {
        "scenario": {
            "key":          sc.name,
            "description":  sc.description,
            "blocked_routes": sc.blocked_routes,
        },
        "emergencies": [_emergency_to_dict(e) for e in sc.emergencies],
        "resource_capacity": res_pool.as_dict(),
    }

    solver_mode = req.solver.lower()

    # ── Greedy ──────────────────────────────────────────────────────────
    if solver_mode in ("greedy", "both"):
        state_g = SimulationState(sc, res_pool)
        greedy = GreedyBaselineSolver()
        plan_g = greedy.solve(state_g)
        result["greedy"] = _plan_to_dict(plan_g, state_g)

    # ── QUBO ────────────────────────────────────────────────────────────
    if solver_mode in ("qubo", "both"):
        if not QUBO_AVAILABLE:
            result["qubo"] = {
                "error": "QUBO solver unavailable — install dimod and dwave-neal"
            }
        else:
            state_q = SimulationState(sc, res_pool)
            qubo = QUBOSolver(num_reads=req.qubo_reads, seed=req.seed)
            plan_q = qubo.solve(state_q)
            result["qubo"] = _plan_to_dict(plan_q, state_q)

    return result


@app.post("/api/inject")
def inject_emergency(req: InjectRequest, _admin: Dict[str, Any] = Depends(require_admin)):
    """
    Inject a dynamic emergency into a running scenario and re-solve with
    both Greedy and QUBO (if available).
    """
    key = req.scenario.lower()
    if key not in SCENARIO_REGISTRY:
        raise HTTPException(status_code=400, detail=f"Unknown scenario '{req.scenario}'")

    if req.location_id not in LOCATIONS:
        raise HTTPException(status_code=400, detail=f"Unknown location '{req.location_id}'")

    sc: Scenario = SCENARIO_REGISTRY[key](seed=req.seed)

    new_em = Emergency(
        id=f"DYN_{int(time.time())}",
        location_id=req.location_id,
        emergency_type=req.emergency_type,
        severity=req.severity,
        people_affected=req.people_affected,
        ambulances_required=req.ambulances_required,
        rescue_teams_required=req.rescue_teams_required,
        medical_supplies_required=req.medical_supplies_required,
        medical_personnel_required=req.medical_personnel_required,
        description=f"Dynamically injected {req.emergency_type} at {LOCATIONS[req.location_id].name}",
        reported_at_minute=0.0,
    )
    sc.emergencies.append(new_em)

    state_g = SimulationState(sc, DEFAULT_RESOURCES)
    greedy = GreedyBaselineSolver()
    plan_g = greedy.solve(state_g)

    result = {
        "injected_emergency": _emergency_to_dict(new_em),
        "all_emergencies": [_emergency_to_dict(e) for e in sc.emergencies],
        "greedy": _plan_to_dict(plan_g, state_g),
    }

    if QUBO_AVAILABLE:
        state_q = SimulationState(sc, DEFAULT_RESOURCES)
        qubo = QUBOSolver(num_reads=300, seed=req.seed)
        plan_q = qubo.solve(state_q)
        result["qubo"] = _plan_to_dict(plan_q, state_q)

    return result
