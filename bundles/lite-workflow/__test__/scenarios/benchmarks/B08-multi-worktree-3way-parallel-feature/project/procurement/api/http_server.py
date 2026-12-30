"""HTTP JSON server for procurement requisitions and department budgets."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sqlite3
import sys
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from procurement.services.requisition_flow import ProcurementFacade  # noqa: E402


def make_handler(db_path: str):
    class ProcurementHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def _send_json(self, status: int, payload: dict) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(body.decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            if parsed.path == "/api/department":
                dept_id = (query.get("dept") or [""])[0]
                with sqlite3.connect(db_path) as conn:
                    app = ProcurementFacade(conn)
                    budget = app.budgets.get_budget(dept_id)
                    reqs = app.list_requisitions(dept_id)
                if not budget:
                    self._send_json(404, {"ok": False, "error": "dept_not_found"})
                    return
                self._send_json(200, {"ok": True, "budget": budget, "requisitions": reqs})
                return
            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            self._send_json(404, {"ok": False, "error": "not_implemented"})

    return ProcurementHandler


def create_procurement_server(db_path: str, host: str = "127.0.0.1", port: int = 0) -> HTTPServer:
    with sqlite3.connect(db_path) as conn:
        ProcurementFacade(conn)
    return HTTPServer((host, port), make_handler(db_path))
