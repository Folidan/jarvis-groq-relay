"""Tiny Groq relay for Koyeb (stdlib only, no dependencies).

Listens on 0.0.0.0:$PORT, forwards /openai/v1/... to https://api.groq.com.
Optional shared secret: set PROXY_SECRET, then client must send header
  x-proxy-secret: <PROXY_SECRET>  (or Authorization: Bearer <secret>)
"""
import os
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_raw_upstream = os.environ.get("UPSTREAM_BASE", "https://api.groq.com")
UPSTREAM = "".join(ch for ch in _raw_upstream if ord(ch) >= 32).rstrip("/")
PORT = int(os.environ.get("PORT", "8000"))
SECRET = os.environ.get("PROXY_SECRET", "")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _forward(self):
        if SECRET:
            got = self.headers.get("x-proxy-secret", "")
            if not got:
                auth = self.headers.get("Authorization", "")
                if auth.startswith("Bearer "):
                    got = auth[7:]
            if got != SECRET:
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                body = b'{"error":"unauthorized proxy"}'
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

        length = int(self.headers.get("Content-Length", "0") or 0)
        data = self.rfile.read(length) if length else None

        path = "".join(ch for ch in self.path if ord(ch) >= 32)
        url = UPSTREAM + path
        print("[relay]", self.command, url, flush=True)
        req = urllib.request.Request(url, data=data, method=self.command)
        for h in ("Authorization", "Content-Type", "Accept"):
            if self.headers.get(h):
                req.add_header(h, self.headers[h])
        req.add_header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)")

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
                self.send_response(resp.status)
                for k, v in resp.headers.items():
                    if k.lower() in ("content-type", "content-length", "cache-control"):
                        self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)
        except urllib.error.HTTPError as e:
            body = e.read()
            self.send_response(e.code)
            self.send_header("Content-Type", e.headers.get("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            body = ('{"error":"proxy error: %s"}' % str(e).replace('"', "'")).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    do_GET = do_POST = do_PUT = do_DELETE = _forward

    def log_message(self, fmt, *args):
        print("[relay]", fmt % args, flush=True)


if __name__ == "__main__":
    print(f"[relay] listening on 0.0.0.0:{PORT} -> {UPSTREAM}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
