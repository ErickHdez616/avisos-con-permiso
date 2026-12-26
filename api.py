"""Loopback-only HTTP interface for synthetic events. Python 3.10+."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from dispatch import Outbox, Invalid, Conflict, Missing, token


def unique_mapping(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Invalid("duplicate JSON key")
        result[key] = value
    return result


class Gate(BaseHTTPRequestHandler):
    server_version = "Lab/1"
    def log_message(self, *_args):
        # Do not record user input in request logs.
        return

    def reply(self, code, body):
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def local(self):
        return (self.headers.get("Host") == "127.0.0.1:" + str(self.server.server_port)
                and self.headers.get("Origin") is None)

    def do_GET(self):
        if not self.local():
            return self.reply(403, {"error": "use the local API client"})
        resource = self.path.removeprefix("/v1/messages/")
        try:
            if self.path == "/v1/counts":
                return self.reply(200, self.server.box.stats())
            if self.path.startswith("/v1/messages/") and token(resource, "E"):
                return self.reply(200, self.server.box.status(resource))
        except Missing:
            pass
        except sqlite3.OperationalError:
            return self.reply(503, {"error": "storage temporarily unavailable"})
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        if len(self.headers.get_all("Content-Length", [])) != 1 or "Transfer-Encoding" in self.headers:
            return self.reply(400, {"error": "single content length required"})
        try:
            length = int(self.headers["Content-Length"])
            self.connection.settimeout(3)
            # Drain small rejected bodies before closing so the client receives
            # the HTTP error even on platforms that reset an unread socket.
            raw = self.rfile.read(length) if 0 < length <= 8192 else b""
            if not self.local():
                return self.reply(403, {"error": "use the local API client"})
            if self.path not in ("/v1/events", "/v1/sandbox/tick"):
                return self.reply(404, {"error": "not found"})
            if self.headers.get_content_type() != "application/json":
                return self.reply(415, {"error": "application/json only"})
            if not 0 < length <= 4096:
                return self.reply(413, {"error": "expected 1 to 4096 bytes"})
            if len(raw) != length:
                return self.reply(400, {"error": "incomplete body"})
            data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_mapping)
            if self.path == "/v1/sandbox/tick":
                if not isinstance(data, dict) or set(data) != {"outcome"}:
                    raise Invalid("expected outcome")
                return self.reply(200, self.server.box.tick(data["outcome"]))
            outcome = self.server.box.process(data)
            return self.reply(200 if outcome["replay"] else 201, outcome)
        except Invalid as err:
            self.reply(422, {"error": str(err)})
        except Conflict as err:
            self.reply(409, {"error": str(err)})
        except Missing as err:
            self.reply(404, {"error": str(err)})
        except TimeoutError:
            self.reply(408, {"error": "request timeout"})
        except (ValueError, RecursionError):
            self.reply(400, {"error": "bad input"})
        except sqlite3.OperationalError:
            self.reply(503, {"error": "storage temporarily unavailable"})


def application(box, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), Gate)
    server.box = box
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("avisos.db"))
    parser.add_argument("--port", type=int, default=8172)
    args = parser.parse_args()
    with application(Outbox(args.db).install(), args.port) as server:
        print(f"Local sandbox http://127.0.0.1:{server.server_port}/v1/counts")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
