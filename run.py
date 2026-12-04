"""
run.py
------
One-command launcher for the QDO dashboard.

  1. Installs the backend's Python packages.
  2. Starts the FastAPI backend (server:app) on 127.0.0.1:8000 and waits
     until /api/health responds.
  3. Serves only index.html on 127.0.0.1:3000.
  4. Listens on the Wi-Fi/LAN at port 8001 for two things only, relayed to the backend:
       - /a/<token>: the one-time Approve/Reject page linked from the approver's SMS
       - POST /api/sms/inbound: SMS-forwarder webhook (X-QDO-Webhook-Secret) for YES/NO replies
     Every other path is 404, so the dashboard and admin API stay local.
  5. Opens http://localhost:3000 in the default browser.
  6. Stops everything on Ctrl+C.

Usage:
    python run.py
"""

from __future__ import annotations

import http.server
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX_PATH = os.path.join(HERE, "index.html")

BACKEND_HOST, BACKEND_PORT = "127.0.0.1", 8000
FRONTEND_HOST, FRONTEND_PORT = "127.0.0.1", 3000
WEBHOOK_HOST, WEBHOOK_PORT, WEBHOOK_PATH = "0.0.0.0", 8001, "/api/sms/inbound"
WEBHOOK_MAX_BYTES = 8192
LINK_PATH = re.compile(r"/a/[A-Za-z0-9_-]{8,64}")
HEALTH_URL = f"http://{BACKEND_HOST}:{BACKEND_PORT}/api/health"
DASHBOARD_URL = f"http://localhost:{FRONTEND_PORT}"

PACKAGES = ["fastapi", "uvicorn", "numpy", "networkx", "dimod", "dwave-neal", "python-dotenv"]
HEALTH_TIMEOUT_S = 60


def install_packages() -> None:
    print(f"[run] Installing packages: {', '.join(PACKAGES)}")
    subprocess.check_call(
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-q", *PACKAGES]
    )


def start_backend() -> subprocess.Popen:
    print(f"[run] Starting backend on http://{BACKEND_HOST}:{BACKEND_PORT}")
    return subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "server:app",
            "--host", BACKEND_HOST, "--port", str(BACKEND_PORT),
        ],
        cwd=HERE,
    )


def wait_for_health(proc: subprocess.Popen) -> None:
    deadline = time.time() + HEALTH_TIMEOUT_S
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Backend exited early with code {proc.returncode}")
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=2) as resp:
                if resp.status == 200:
                    print(f"[run] Backend healthy: {resp.read().decode(errors='replace')}")
                    return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Backend did not respond at {HEALTH_URL} within {HEALTH_TIMEOUT_S}s")


class IndexOnlyHandler(http.server.BaseHTTPRequestHandler):
    """Serves index.html at / and /index.html; everything else is 404."""

    def _send_index(self, include_body: bool) -> None:
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        if path not in ("/", "/index.html"):
            self.send_error(404, "Not Found")
            return
        with open(INDEX_PATH, "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if include_body:
            self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        self._send_index(include_body=True)

    def do_HEAD(self) -> None:  # noqa: N802
        self._send_index(include_body=False)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"[frontend] {self.address_string()} - {fmt % args}\n")


def start_frontend() -> http.server.ThreadingHTTPServer:
    server = http.server.ThreadingHTTPServer((FRONTEND_HOST, FRONTEND_PORT), IndexOnlyHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[run] Serving index.html on http://{FRONTEND_HOST}:{FRONTEND_PORT}")
    return server


class SmsReplyRelay(http.server.BaseHTTPRequestHandler):
    """LAN-facing relay that accepts only POST /api/sms/inbound and passes it to the local backend."""

    def _reply(self, code: int, body: bytes, ctype: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _relay(self, method: str) -> None:
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        is_link = LINK_PATH.fullmatch(path) is not None
        if not (is_link or (method == "POST" and path == WEBHOOK_PATH)):
            return self._reply(404, b'{"error":"not_found"}')
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= WEBHOOK_MAX_BYTES:
            return self._reply(413, b'{"error":"too_large"}')
        req = urllib.request.Request(
            f"http://{BACKEND_HOST}:{BACKEND_PORT}{path}", data=self.rfile.read(n) if method == "POST" else None,
            method=method,
            headers={"Content-Type": self.headers.get("Content-Type", "application/json"),
                     "X-QDO-Webhook-Secret": self.headers.get("X-QDO-Webhook-Secret", "")})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                self._reply(resp.status, resp.read(), resp.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as exc:
            self._reply(exc.code, exc.read(), exc.headers.get("Content-Type", "application/json"))
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            self._reply(502, b'{"error":"backend_unavailable"}')

    def do_POST(self) -> None:  # noqa: N802
        self._relay("POST")

    def do_GET(self) -> None:  # noqa: N802
        self._relay("GET")

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write(f"[sms-webhook] {self.address_string()} - {fmt % args}\n")


def start_webhook_relay():
    try:
        server = http.server.ThreadingHTTPServer((WEBHOOK_HOST, WEBHOOK_PORT), SmsReplyRelay)
    except OSError as exc:
        print(f"[run] SMS reply webhook not started on port {WEBHOOK_PORT}: {exc}")
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"[run] LAN listener on port {WEBHOOK_PORT} (only /a/<token> approval links and POST {WEBHOOK_PATH})")
    return server


def stop_backend(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def main() -> int:
    install_packages()

    backend = start_backend()
    frontend = relay = None
    try:
        wait_for_health(backend)
        frontend = start_frontend()
        relay = start_webhook_relay()
        print(f"[run] Opening {DASHBOARD_URL}")
        webbrowser.open(DASHBOARD_URL)
        print("[run] Running. Press Ctrl+C to stop both servers.")
        while backend.poll() is None:
            time.sleep(0.5)
        print(f"[run] Backend exited with code {backend.returncode}")
        return backend.returncode or 1
    except KeyboardInterrupt:
        print("\n[run] Ctrl+C received, shutting down...")
        return 0
    except RuntimeError as exc:
        print(f"[run] ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        if relay is not None:
            relay.shutdown()
            relay.server_close()
        if frontend is not None:
            frontend.shutdown()
            frontend.server_close()
        stop_backend(backend)
        print("[run] Both servers stopped.")


if __name__ == "__main__":
    sys.exit(main())
