"""Tiny stdlib web server: serves the phone page and the JSON API.

Run:  python3 backend/server.py            (computer: http://localhost:8000)
      HTTPS=1 python3 backend/server.py    (phone GPS: https://<laptop-ip>:8000)
Phone browsers only allow GPS on https or localhost. HTTPS=1 makes a
self-signed certificate (needs the `openssl` command); the phone will show a
security warning once, which you accept for this prototype. The "Test
controls" on the page work on a computer and a phone without any GPS.

Accounts: see auth.py. The map, schedule and guidance APIs need a login.
The Arduino bridge reads /api/device-frame, which only answers requests that
come from the same computer (localhost).
"""
import json
import os
import socket
import ssl
import subprocess
import sys
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(__file__))
import auth  # noqa: E402
import campus  # noqa: E402

WEB_DIR = os.path.join(os.path.dirname(__file__), "..", "web")
MAX_BODY = 10_000
COOKIE = "session"

# last state posted by the phone; the Arduino bridge reads it back out
STATE = {"lat": None, "lng": None, "heading": 0, "dest": None, "floor": 1}


class Handler(BaseHTTPRequestHandler):
    # ---------- helpers ----------
    def _json(self, obj, code=200, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _token(self):
        c = SimpleCookie(self.headers.get("Cookie", ""))
        return c[COOKIE].value if COOKIE in c else None

    def _user(self):
        return auth.user_for(self._token())

    def _cookie(self, token, max_age):
        parts = [f"{COOKIE}={token}", "Path=/", "HttpOnly", "SameSite=Lax",
                 f"Max-Age={max_age}"]
        if (self.headers.get("X-Forwarded-Proto") == "https"
                or isinstance(self.connection, ssl.SSLSocket)):
            parts.append("Secure")
        return {"Set-Cookie": "; ".join(parts)}

    def _require_user(self):
        user = self._user()
        if not user:
            self._json({"error": "Please log in."}, 401)
        return user

    def _require_admin(self):
        user = self._require_user()
        if user and user["role"] != "admin":
            self._json({"error": "Admins only."}, 403)
            return None
        return user

    def _body(self):
        if "application/json" not in self.headers.get("Content-Type", ""):
            raise ValueError("expected JSON")
        n = int(self.headers.get("Content-Length", 0))
        if n > MAX_BODY:
            raise ValueError("body too large")
        data = json.loads(self.rfile.read(n) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        return data

    # ---------- GET ----------
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == "/api/me":
                user = self._user()
                return self._json({"user": user})

            if u.path == "/api/device-frame":  # Arduino bridge, same computer only
                if self.client_address[0] not in ("127.0.0.1", "::1"):
                    return self._json({"error": "local only"}, 403)
                s = STATE
                if s["lat"] is None or not s["dest"]:
                    return self._json({"error": "no state yet"})
                return self._json(campus.guidance(
                    s["lat"], s["lng"], s["heading"], s["dest"], s["floor"]))

            if u.path == "/api/places":
                if not self._require_user():
                    return
                return self._json([
                    dict(id=k, name=v[0], lat=v[1], lng=v[2], floor=v[3], kind=v[4])
                    for k, v in campus.NODES.items()])
            if u.path == "/api/schedule":
                if not self._require_user():
                    return
                return self._json(campus.schedule_for(q.get("dept", "BSIT").upper()))
            if u.path == "/api/guidance":
                if not self._require_user():
                    return
                return self._json(campus.guidance(
                    float(q["lat"]), float(q["lng"]), float(q.get("heading", 0)),
                    q["to"], int(q.get("floor", 1))))

            if u.path == "/api/admin/users":
                if not self._require_admin():
                    return
                return self._json(auth.list_users())
        except (KeyError, ValueError) as e:
            return self._json({"error": f"bad request: {e}"}, 400)
        return self._static(u.path)

    # ---------- POST ----------
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self._body()
            if path == "/api/signup":
                user = auth.signup(data.get("username"), data.get("password"),
                                   data.get("dept"))
                token, _ = auth.login(user["username"], data["password"])
                return self._json({"user": user}, 201, self._cookie(token, auth.SESSION_TTL))
            if path == "/api/login":
                token, user = auth.login(data.get("username"), data.get("password"))
                return self._json({"user": user}, 200, self._cookie(token, auth.SESSION_TTL))
            if path == "/api/logout":
                auth.logout(self._token())
                return self._json({"ok": True}, 200, self._cookie("", 0))
            if path == "/api/state":
                if not self._require_user():
                    return
                for k in STATE:
                    if k in data:
                        STATE[k] = data[k]
                return self._json({"ok": True})
            if path == "/api/admin/delete-user":
                admin = self._require_admin()
                if not admin:
                    return
                auth.delete_user(admin["username"], data.get("username"))
                return self._json({"ok": True})
            if path == "/api/admin/set-role":
                admin = self._require_admin()
                if not admin:
                    return
                auth.set_role(admin["username"], data.get("username"), data.get("role"))
                return self._json({"ok": True})
            return self._json({"error": "not found"}, 404)
        except auth.AuthError as e:
            return self._json({"error": str(e)}, e.code)
        except ValueError as e:
            return self._json({"error": f"bad request: {e}"}, 400)

    # ---------- static ----------
    def _static(self, path):
        path = "/index.html" if path == "/" else path
        full = os.path.normpath(os.path.join(WEB_DIR, path.lstrip("/")))
        if not full.startswith(os.path.normpath(WEB_DIR)) or not os.path.isfile(full):
            self.send_error(404)
            return
        with open(full, "rb") as f:
            body = f.read()
        ctype = "text/html" if full.endswith(".html") else "text/plain"
        self.send_response(200)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def lan_ip():
    """This computer's address on the local network (what the phone types)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # no packet is sent; just picks the route
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def ensure_cert(ip):
    """Make (once) a self-signed certificate in backend/data. Returns (cert, key) or None."""
    d = os.path.join(os.path.dirname(__file__), "data")
    cert, key = os.path.join(d, "cert.pem"), os.path.join(d, "key.pem")
    if os.path.exists(cert) and os.path.exists(key):
        return cert, key
    os.makedirs(d, exist_ok=True)
    san = f"subjectAltName=DNS:localhost,IP:127.0.0.1,IP:{ip}"
    try:
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365",
             "-keyout", key, "-out", cert, "-subj", "/CN=campus-navigator", "-addext", san],
            check=True, capture_output=True)
        os.chmod(key, 0o600)
        return cert, key
    except (OSError, subprocess.CalledProcessError) as e:
        print("Could not create a certificate:", getattr(e, "stderr", b"").decode() or e)
        return None


if __name__ == "__main__":
    note = auth.ensure_admin()
    if note:
        print("=" * 50)
        print(note)
        print("=" * 50)
    port = int(os.environ.get("PORT", 8000))
    ip = lan_ip()
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    scheme = "http"
    if os.environ.get("HTTPS") == "1":
        files = ensure_cert(ip)
        if files:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(*files)
            # handshake happens in the request thread, so one stalled phone can't block others
            httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True,
                                           do_handshake_on_connect=False)
            scheme = "https"
        else:
            print("Falling back to http. Install openssl (Git for Windows includes it) "
                  "or use a tunnel such as ngrok for phone GPS.")
    print(f"Campus navigator running.")
    print(f"  This computer: {scheme}://localhost:{port}")
    print(f"  Phone (same Wi-Fi): {scheme}://{ip}:{port}")
    if scheme == "https":
        print("  The phone shows a security warning the first time: choose Advanced, then proceed.")
    elif ip != "127.0.0.1":
        print("  Phone GPS needs https: restart with HTTPS=1 (see README).")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
