"""SEAM — this is where the inbound engine (Track A) would pick up:
enrichment, qualification, routing, using the lead's own assessment answers
(zero-party data). This stub only receives POST /lead and logs it.
Run: python -m src.webhook_stub  (then POST JSON to http://localhost:8808/lead)"""

import json
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEADS_FILE = ROOT / "runs" / "leads.jsonl"
PORT = 8808


class LeadHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/lead":
            self.send_error(404, "only POST /lead exists")
            return
        length = int(self.headers.get("Content-Length", 0))
        try:
            lead = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self.send_error(400, "body must be JSON")
            return

        entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "lead": lead}
        LEADS_FILE.parent.mkdir(exist_ok=True)
        with LEADS_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

        body = json.dumps({"status": "received"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(f"[webhook] {fmt % args}")


def main() -> None:
    server = HTTPServer(("127.0.0.1", PORT), LeadHandler)
    print(f"[webhook] listening on http://127.0.0.1:{PORT}/lead — Ctrl+C to stop")
    server.serve_forever()


if __name__ == "__main__":
    main()
