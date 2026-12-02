"""Local HTTP workloads for the isolated media and lock lab."""

import argparse
import hashlib
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
import json
from pathlib import Path
import time


CHUNK = bytes(range(256)) * 512
CHUNKS = 64
CHUNK_INTERVAL = 0.045
TRANSFER_SIZE = len(CHUNK) * CHUNKS
TRANSFER_HASH = hashlib.sha256(CHUNK * CHUNKS).hexdigest()


def emit(data):
    print(json.dumps(data), flush=True)


class LabService(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, body, status=200):
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def serve_media(self):
        if self.path == "/health":
            self.reply({"status": "ready"})
            return
        if self.path != "/media.bin":
            self.reply({"error": "unknown resource"}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(TRANSFER_SIZE))
        self.end_headers()
        try:
            for index in range(CHUNKS):
                if index:
                    time.sleep(CHUNK_INTERVAL)
                self.wfile.write(CHUNK)
        except (BrokenPipeError, ConnectionResetError):
            return

    def handle_lock(self):
        if self.path != "/state":
            status = 404
        elif self.headers.get("Authorization") != "Bearer " + self.server.token:
            status = 401
        elif self.command == "POST":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 128:
                    raise ValueError
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict) or type(payload.get("locked")) is not bool:
                    raise ValueError
                self.server.locked = payload["locked"]
                status = 200
            except (ValueError, UnicodeDecodeError):
                status = 400
        else:
            status = 200
        record = {"peer": self.client_address[0], "method": self.command,
                  "status": status, "locked": self.server.locked}
        with self.server.audit.open("a", encoding="utf-8") as audit:
            audit.write(json.dumps(record) + "\n")
        self.reply({"locked": self.server.locked} if status == 200 else {"error": status}, status)

    def do_GET(self):
        if self.server.role == "media":
            self.serve_media()
        else:
            self.handle_lock()

    def do_POST(self):
        if self.server.role == "lock":
            self.handle_lock()
        else:
            self.reply({"error": "unsupported request"}, 405)


def serve(args):
    server_type = ThreadingHTTPServer if args.role == "media" else HTTPServer
    with server_type((args.host, args.port), LabService) as server:
        server.role = args.role
        server.token = args.token
        server.audit = args.audit
        server.locked = True
        print("Listening", flush=True)
        server.serve_forever()


def request(args):
    conn = HTTPConnection(args.host, args.port, timeout=4)
    if args.command == "health":
        path, method, body = "/health", "GET", None
    else:
        path, method = "/state", "GET" if args.locked is None else "POST"
        body = None if args.locked is None else json.dumps({"locked": args.locked == "true"})
    try:
        conn.request(method, path, body=body, headers={"Authorization": "Bearer " + args.token})
        result = conn.getresponse()
        emit({"status": result.status, "body": json.load(result)})
    except ConnectionRefusedError:
        emit({"outcome": "connection_refused"})
    finally:
        conn.close()


def download(args):
    conn = HTTPConnection(args.host, args.port, timeout=4)
    started = time.monotonic()
    size = 0
    digest = hashlib.sha256()
    try:
        conn.request("GET", "/media.bin")
        result = conn.getresponse()
        if result.status != 200:
            raise RuntimeError(f"media service returned HTTP {result.status}")
        while chunk := result.read(len(CHUNK)):
            digest.update(chunk)
            if not size:
                emit({"stage": "transferring", "bytes": len(chunk)})
            size += len(chunk)
        if size != TRANSFER_SIZE or digest.hexdigest() != TRANSFER_HASH:
            raise RuntimeError("media transfer failed integrity check")
        emit({"stage": "complete", "bytes": size,
              "duration_ms": round((time.monotonic() - started) * 1000)})
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("serve", "download", "health", "lock"):
        command = commands.add_parser(name)
        command.add_argument("host")
        command.add_argument("port", type=int)
        command.add_argument("--token", default="")
        if name == "serve":
            command.add_argument("role", choices=("media", "lock"))
            command.add_argument("--audit", type=Path)
        elif name == "lock":
            command.add_argument("--locked", choices=("true", "false"))
    args = parser.parse_args()
    if args.command == "serve":
        if args.role == "lock" and (not args.token or args.audit is None):
            parser.error("the lock service requires --token and --audit")
        serve(args)
    elif args.command == "download":
        download(args)
    else:
        request(args)


if __name__ == "__main__":
    main()
