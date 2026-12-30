"""HTTP JSON server for store roster and manager shift locks."""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sqlite3
import sys
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server.db.schema import init_db, seed_demo_shifts  # noqa: E402
from server.services.roster_service import list_day_shifts, set_shift_lock  # noqa: E402


def make_handler(db_path: str):
    class RosterHandler(BaseHTTPRequestHandler):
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
            if parsed.path == "/api/roster":
                query = parse_qs(parsed.query)
                work_date = (query.get("date") or [""])[0]
                viewer = (query.get("viewer") or [""])[0]
                with sqlite3.connect(db_path) as conn:
                    shifts = list_day_shifts(conn, work_date)
                self._send_json(200, {"work_date": work_date, "viewer": viewer, "shifts": shifts})
                return
            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/api/manager/lock":
                data = self._read_json()
                with sqlite3.connect(db_path) as conn:
                    res = set_shift_lock(conn, str(data.get("shift_id", "")), bool(data.get("locked", True)))
                self._send_json(200 if res["ok"] else 404, res)
                return
            self._send_json(404, {"ok": False, "error": "not_found"})

    return RosterHandler


def create_server(db_path: str, host: str = "127.0.0.1", port: int = 0) -> HTTPServer:
    with sqlite3.connect(db_path) as conn:
        init_db(conn)
    return HTTPServer((host, port), make_handler(db_path))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    if args.seed:
        with sqlite3.connect(args.db) as conn:
            seed_demo_shifts(conn)
    server = create_server(args.db, port=args.port)
    print(json.dumps({"port": server.server_address[1]}), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
