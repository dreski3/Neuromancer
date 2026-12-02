"""Serve the apartment dashboard and follow a local lab event file."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import time
from urllib.parse import urlsplit


APARTMENT = Path(__file__).resolve().parents[1] / "apartment-kit-simulation.html"
MAX_RECORD_BYTES = 4096


def make_handler(events):
    class DashboardHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/":
                body = APARTMENT.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/lab-events":
                self.stream_events()
            else:
                self.send_error(404)

        def stream_events(self):
            last_id = self.headers.get("Last-Event-ID", "")
            offset = int(last_id) if last_id.isascii() and last_id.isdecimal() and len(last_id) < 20 else 0
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(b": connected\n\n")
                heartbeat = time.monotonic() + 10
                while True:
                    if events.is_file():
                        with events.open("rb") as source:
                            source.seek(offset)
                            while line := source.readline(MAX_RECORD_BYTES + 1):
                                if not line.endswith(b"\n") and len(line) <= MAX_RECORD_BYTES:
                                    break  # The writer has not finished this record.
                                offset = source.tell()
                                if len(line) <= MAX_RECORD_BYTES:
                                    self.send_record(line, offset)
                    if time.monotonic() >= heartbeat:
                        self.wfile.write(b": heartbeat\n\n")
                        heartbeat = time.monotonic() + 10
                    time.sleep(0.2)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                return

        def send_record(self, line, offset):
            try:
                record = json.loads(line)
            except (UnicodeDecodeError, ValueError):
                return
            if not isinstance(record, dict) or record.get("type") != "enforcement-step":
                return
            data = json.dumps(record, separators=(",", ":"))
            self.wfile.write(f"id: {offset}\ndata: {data}\n\n".encode("ascii"))

    return DashboardHandler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=Path, default=Path(".lab-events.jsonl"),
                        help="Append-only JSON Lines event file")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.events)) as server:
        print(f"Dashboard at http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
