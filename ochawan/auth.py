"""Password hashing and session cookie authentication for standalone SQLite edition."""

import datetime
import hashlib
import hmac
import secrets

from ochawan.db import con
from ochawan.http_utils import parse_cookies
from ochawan.version import COOKIE_NAME, SESSION_DAYS


def digest(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000
    ).hex()


def has_any_user():
    cur = con.execute("SELECT COUNT(*) AS n FROM users")
    row = cur.fetchone()
    cur.close()
    return bool(row and row["n"] > 0)


def create_user(login, password):
    login = (login or "").strip()
    if not login or len(login) > 60:
        raise ValueError("ログインIDは1～60文字で入力してください。")
    if len(password or "") < 6:
        raise ValueError("パスワードは6文字以上で入力してください。")
    cur = con.execute("SELECT id FROM users WHERE login = ?", (login,))
    exists = cur.fetchone()
    cur.close()
    if exists:
        raise ValueError("同じログインIDが既に登録されています。")
    salt = secrets.token_hex(16)
    pw_hash = digest(password, salt)
    cur = con.execute(
        "INSERT INTO users(login, salt, pw) VALUES(?, ?, ?)",
        (login, salt, pw_hash),
    )
    uid = cur.lastrowid
    cur.close()
    con.commit()
    return uid


def verify_login(login, password):
    cur = con.execute("SELECT * FROM users WHERE login = ?", ((login or "").strip(),))
    row = cur.fetchone()
    cur.close()
    if row and hmac.compare_digest(row["pw"], digest(password or "", row["salt"])):
        return row
    return None


def _utc_now_iso(days_offset=0):
    dt = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    if days_offset:
        dt = dt + datetime.timedelta(days=days_offset)
    return dt.isoformat()


def create_session(user_id):
    token = secrets.token_urlsafe(36)
    expiry = _utc_now_iso(SESSION_DAYS)
    cur = con.execute(
        "INSERT INTO sessions(token, user_id, expires_at) VALUES(?, ?, ?)",
        (token, user_id, expiry),
    )
    cur.close()
    con.commit()
    return token


def delete_session(token):
    if not token:
        return
    cur = con.execute("DELETE FROM sessions WHERE token = ?", (token,))
    cur.close()
    con.commit()


def revoke_all_sessions():
    """Invalidate all active sessions (used on standalone launcher startup/shutdown)."""
    cur = con.execute("DELETE FROM sessions")
    cur.close()
    con.commit()


def session_cookie_header(token, clear=False):
    parts = [COOKIE_NAME + "=" + ("" if clear else token), "Path=/"]
    if clear:
        parts.append("Max-Age=0")
    else:
        parts.append("Max-Age=" + str(SESSION_DAYS * 86400))
    parts.append("HttpOnly")
    parts.append("SameSite=Lax")
    return ("Set-Cookie", "; ".join(parts))


def current_token(cookie_header=""):
    return parse_cookies(cookie_header).get(COOKIE_NAME, "")


def cookie_user(cookie_header=""):
    token = current_token(cookie_header)
    if not token:
        return None
    cur = con.execute(
        "SELECT user_id, expires_at FROM sessions WHERE token = ?", (token,)
    )
    row = cur.fetchone()
    cur.close()
    if row and row["expires_at"] > _utc_now_iso():
        return row["user_id"]
    return None
