"""
run.py
------
One-command launcher for the QDO dashboard.

  1. Installs the backend's Python packages.
  2. Starts the FastAPI backend (server:app) on 127.0.0.1:8000 and waits
     until /api/health responds.
  3. Serves only index.html on 127.0.0.1:3000.
  4. Opens http://localhost:3000 in the default browser.
  5. Stops both servers on Ctrl+C.

Usage:
    python run.py
"""

from __future__ import annotations

import http.server
import os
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
    frontend = None
    try:
        wait_for_health(backend)
        frontend = start_frontend()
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
        if frontend is not None:
            frontend.shutdown()
            frontend.server_close()
        stop_backend(backend)
        print("[run] Both servers stopped.")


if __name__ == "__main__":
    sys.exit(main())
