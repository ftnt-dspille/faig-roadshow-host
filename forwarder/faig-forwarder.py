#!/usr/bin/env python3
"""Local plain-HTTP -> gateway HTTPS forwarder for the FortiAgent engine.

The Linux FortiAgent engine ignores every CA mechanism for model calls
(provider CA, NODE_EXTRA_CA_CERTS, OS store, NSS) AND mis-dispatches when a
provider CA is set (constraint F-C, PLAN-fortiagent-pivot.md). The proven
pattern: the engine points its provider at
http://127.0.0.1:<LISTEN_PORT>/ai/openai/v1 and this forwarder relays to the
real gateway over HTTPS with certificate verification disabled - loopback
only, so nothing else can use the bypass.

Configured from /etc/lab-host/forwarder.env (written by the forwarder task
from instance.env's GATEWAY_URL):
  UPSTREAM_URL=https://<gateway-host>   LISTEN_PORT=19090
Standard library only.
"""
import http.client
import http.server
import json
import os
import ssl
import urllib.parse

UPSTREAM_URL = os.environ.get("UPSTREAM_URL", "")
LISTEN_PORT = int(os.environ.get("LISTEN_PORT", "19090"))
UPSTREAM = urllib.parse.urlparse(UPSTREAM_URL)

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

HOP_HEADERS = {"connection", "keep-alive", "proxy-authenticate",
               "proxy-authorization", "te", "trailers",
               "transfer-encoding", "upgrade", "host", "content-length"}


def read_body(rfile, headers):
    length = headers.get("Content-Length")
    if length:
        return rfile.read(int(length))
    if (headers.get("Transfer-Encoding", "").lower() == "chunked"):
        chunks = []
        while True:
            line = rfile.readline().strip()
            size = int(line.split(b";")[0] or b"0", 16)
            if size == 0:
                rfile.readline()
                break
            chunks.append(rfile.read(size))
            rfile.readline()
        return b"".join(chunks)
    return None


class Proxy(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # journal-friendly, no bodies
        print(f"faig-forwarder: {self.address_string()} {fmt % args}")

    def _relay(self):
        if not UPSTREAM.hostname:
            self._fail(500, "forwarder: UPSTREAM_URL not configured")
            return
        body = read_body(self.rfile, self.headers)
        if self.command == "POST" and "chat/completions" in self.path:
            try:  # last governed turn on disk - handy for class debugging
                with open("/tmp/faig-req-last.json", "wb") as handle:
                    handle.write(body or b"")
            except OSError:
                pass
        headers = {k: v for k, v in self.headers.items()
                   if k.lower() not in HOP_HEADERS}
        headers["Host"] = UPSTREAM.netloc
        try:
            conn = http.client.HTTPSConnection(
                UPSTREAM.hostname, UPSTREAM.port or 443, context=CTX, timeout=120)
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
        except OSError as exc:
            self._fail(502, f"forwarder: upstream unreachable ({exc})")
            return
        self.send_response(resp.status)
        for key, value in resp.getheaders():
            if key.lower() not in ("transfer-encoding", "content-length",
                                   "connection", "keep-alive"):
                self.send_header(key, value)
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        try:
            while True:
                # read1, not read: read(amt) on a chunked stream blocks until
                # it has filled amt (the whole body) - it would collapse SSE
                # turns into one burst. read1 returns whatever is available.
                chunk = resp.read1(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()  # stream SSE turns as they arrive
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            conn.close()

    def _fail(self, code, message):
        body = json.dumps({"error": {"message": message}}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _relay


def main():
    if not UPSTREAM_URL:
        raise SystemExit("faig-forwarder: UPSTREAM_URL missing (forwarder.env)")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", LISTEN_PORT), Proxy)
    print(f"faig-forwarder: 127.0.0.1:{LISTEN_PORT} -> {UPSTREAM_URL}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
