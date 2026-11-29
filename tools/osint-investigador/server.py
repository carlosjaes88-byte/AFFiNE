#!/usr/bin/env python3
"""OSINT Investigador: servidor local.

Uso:  python3 server.py            (http://127.0.0.1:8765)
      python3 server.py --port 9000 --host 0.0.0.0
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from osint import engine, policy

ROOT = Path(__file__).parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
AUDIT = DATA / "audit.jsonl"

RATE_WINDOW, RATE_MAX = 600, 30  # 30 investigaciones cada 10 minutos por IP
_hits: dict[str, deque] = {}
_lock = threading.Lock()


def rate_ok(ip: str) -> bool:
    now = time.time()
    with _lock:
        q = _hits.setdefault(ip, deque())
        while q and now - q[0] > RATE_WINDOW:
            q.popleft()
        if len(q) >= RATE_MAX:
            return False
        q.append(now)
        return True


def audit(record: dict) -> None:
    DATA.mkdir(exist_ok=True)
    with _lock, AUDIT.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


class Handler(BaseHTTPRequestHandler):
    server_version = "OSINTInvestigador/1.0"

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def log_message(self, fmt, *args):  # registro breve en consola
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/meta":
            return self._json(200, {"sources": engine.catalog(), "purposes": policy.PURPOSES})
        if path == "/api/audit":
            rows = AUDIT.read_text(encoding="utf-8").splitlines()[-50:] if AUDIT.exists() else []
            return self._json(200, [json.loads(r) for r in reversed(rows)])
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (STATIC / rel).resolve()
        if not str(target).startswith(str(STATIC.resolve())) or not target.is_file():
            return self._json(404, {"error": "No encontrado"})
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def do_POST(self):
        if self.path != "/api/investigate":
            return self._json(404, {"error": "No encontrado"})
        ip = self.client_address[0]
        if not rate_ok(ip):
            return self._json(429, {"error": "Demasiadas consultas. Espera unos minutos."})
        try:
            length = min(int(self.headers.get("Content-Length", 0)), 20_000)
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"error": "Solicitud mal formada"})
        try:
            report = engine.investigate(payload)
        except policy.PolicyError as e:
            audit({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ip": ip, "result": "rechazada",
                   "kind": payload.get("kind"), "name": str(payload.get("name", ""))[:120],
                   "purpose": payload.get("purpose"), "reason": str(e)})
            return self._json(422, {"error": str(e)})
        audit({"at": report["generated_at"], "ip": ip, "result": "ok", "id": report["id"],
               "kind": report["subject"]["kind"], "name": report["subject"]["name"],
               "purpose": report["purpose"]["code"], "notes": report["purpose"]["notes"],
               "findings": len(report["findings"])})
        self._json(200, report)


def main():
    ap = argparse.ArgumentParser(description="OSINT Investigador")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"OSINT Investigador en http://{a.host}:{a.port}  (Ctrl+C para salir)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
