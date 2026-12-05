"""Accounts for the campus navigator: signup, login, sessions, admin role.

- Passwords are never stored: only a salted PBKDF2-SHA256 hash.
- Users live in backend/data/users.json (created on first run, keep it out of git).
- Sessions are random tokens kept in memory, sent to the browser as an
  HttpOnly cookie. Restarting the server logs everyone out.
- An admin account is created on first run. Set ADMIN_USERNAME and
  ADMIN_PASSWORD in the environment to choose it; otherwise the username is
  "admin" and a random password is printed ONCE in the server console.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
USERS_FILE = os.path.join(DATA_DIR, "users.json")
DEPARTMENTS = ("BSIT", "BSIS")
ROLES = ("student", "admin")
ITERATIONS = 200_000
SESSION_TTL = 60 * 60 * 12  # 12 hours
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,24}$")

_lock = threading.Lock()
_sessions = {}   # token -> (username, expires_at)
_failures = {}   # username -> (count, locked_until)


class AuthError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS).hex()


def _load():
    if not os.path.exists(USERS_FILE):
        return {}
    with open(USERS_FILE, encoding="utf-8") as f:
        users = json.load(f)
    for u in users.values():          # accounts made before the IS -> BSIS rename
        if u.get("dept") == "IS":
            u["dept"] = "BSIS"
    return users


def _save(users):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = USERS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2)
    os.replace(tmp, USERS_FILE)
    try:
        os.chmod(USERS_FILE, 0o600)
    except OSError:
        pass


def _make_user(password, role, dept):
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "hash": _hash(password, salt),
            "role": role, "dept": dept, "created": int(time.time())}


def public(username, user):
    return {"username": username, "role": user["role"], "dept": user["dept"]}


def _check_password_rules(password):
    if len(password) < 8:
        raise AuthError("Password must be at least 8 characters.")
    if len(password) > 128:
        raise AuthError("Password is too long.")


def ensure_admin():
    """Create the admin account on first run. Returns a message to print or None."""
    with _lock:
        users = _load()
        if any(u["role"] == "admin" for u in users.values()):
            return None
        name = os.environ.get("ADMIN_USERNAME", "admin")
        pw = os.environ.get("ADMIN_PASSWORD")
        generated = pw is None
        if generated:
            pw = secrets.token_urlsafe(12)
        users[name] = _make_user(pw, "admin", "BSIT")
        _save(users)
    if generated:
        return (f"Admin account created.\n  username: {name}\n  password: {pw}\n"
                "  (shown once - log in and note it down, or set ADMIN_PASSWORD)")
    return f"Admin account '{name}' created from ADMIN_USERNAME / ADMIN_PASSWORD."


def signup(username, password, dept):
    username = (username or "").strip()
    if not USERNAME_RE.match(username):
        raise AuthError("Username must be 3-24 letters, numbers, dot, dash or underscore.")
    _check_password_rules(password or "")
    if dept not in DEPARTMENTS:
        raise AuthError("Pick a department: " + ", ".join(DEPARTMENTS))
    with _lock:
        users = _load()
        if any(k.lower() == username.lower() for k in users):
            raise AuthError("That username is taken.", 409)
        users[username] = _make_user(password, "student", dept)  # signup is never admin
        _save(users)
        return public(username, users[username])


def login(username, password):
    username = (username or "").strip()
    now = time.time()
    with _lock:
        count, locked_until = _failures.get(username, (0, 0))
        if locked_until > now:
            raise AuthError("Too many failed attempts. Try again in a few minutes.", 429)
        users = _load()
        user = users.get(username)
        # hash even for unknown users so response time doesn't reveal which exist
        salt = bytes.fromhex(user["salt"]) if user else b"\x00" * 16
        ok = hmac.compare_digest(_hash(password or "", salt),
                                 user["hash"] if user else "0" * 64)
        if not (user and ok):
            count += 1
            _failures[username] = (count, now + 300 if count >= 5 else 0)
            raise AuthError("Wrong username or password.", 401)
        _failures.pop(username, None)
        token = secrets.token_urlsafe(32)
        _sessions[token] = (username, now + SESSION_TTL)
        return token, public(username, user)


def logout(token):
    with _lock:
        _sessions.pop(token, None)


def user_for(token):
    """Return the public user dict for a session token, or None."""
    if not token:
        return None
    with _lock:
        entry = _sessions.get(token)
        if not entry or entry[1] < time.time():
            _sessions.pop(token, None)
            return None
        user = _load().get(entry[0])
        return public(entry[0], user) if user else None


def list_users():
    with _lock:
        return [dict(public(k, v), created=v["created"]) for k, v in sorted(_load().items())]


def delete_user(admin_name, target):
    with _lock:
        users = _load()
        if target not in users:
            raise AuthError("No such user.", 404)
        if target == admin_name:
            raise AuthError("You can't delete your own account.")
        del users[target]
        _save(users)
        for t, (u, _) in list(_sessions.items()):
            if u == target:
                del _sessions[t]


def set_role(admin_name, target, role):
    if role not in ROLES:
        raise AuthError("Unknown role.")
    with _lock:
        users = _load()
        if target not in users:
            raise AuthError("No such user.", 404)
        if target == admin_name and role != "admin":
            raise AuthError("You can't remove your own admin role.")
        users[target]["role"] = role
        _save(users)
