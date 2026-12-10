"""Small LAN-only admin store: salted credentials, expiring sessions and durable secrets."""

import hashlib
import os
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken


class AuthStore:
    SESSION_SECONDS = 12 * 3600
    ITERATIONS = 600_000

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.key_path = self.path.with_suffix(".fernet-key")
        with closing(self._connect()) as conn:
            with conn:
                conn.execute("CREATE TABLE IF NOT EXISTS admin_account "
                             "(username TEXT PRIMARY KEY, salt BLOB NOT NULL, password_hash TEXT NOT NULL)")
                conn.execute("CREATE TABLE IF NOT EXISTS admin_sessions "
                             "(token_hash TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires_at INTEGER NOT NULL)")
                conn.execute("CREATE TABLE IF NOT EXISTS admin_secrets "
                             "(name TEXT PRIMARY KEY, encrypted_value BLOB NOT NULL)")
                if conn.execute("SELECT 1 FROM admin_account").fetchone() is None:
                    password = os.getenv("MIU_INITIAL_ADMIN_PASSWORD", "")
                    if len(password) < 12:
                        raise ValueError(
                            "Set MIU_INITIAL_ADMIN_PASSWORD to at least 12 characters for a new database.")
                    salt = os.urandom(16)
                    conn.execute("INSERT INTO admin_account VALUES (?,?,?)",
                                 ("admin", salt, self._digest(password, salt)))

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @classmethod
    def _digest(cls, password, salt):
        return hashlib.pbkdf2_hmac("sha256", password.encode(), salt,
                                  cls.ITERATIONS).hex()

    def authenticate(self, username, password):
        if not isinstance(username, str) or not isinstance(password, str):
            return False
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT salt,password_hash FROM admin_account WHERE username=?",
                               (username,)).fetchone()
        # Always perform a KDF even for unknown usernames, to reduce timing differences.
        salt, expected = row if row else (b"\x00" * 16, "0" * 64)
        return secrets.compare_digest(self._digest(password, salt), expected) and row is not None

    @staticmethod
    def _hash_token(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def new_session(self, now=None):
        now = int(time.time() if now is None else now)
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with closing(self._connect()) as conn:
            with conn:
                conn.execute("DELETE FROM admin_sessions WHERE expires_at < ?", (now,))
                conn.execute("INSERT INTO admin_sessions VALUES (?,?,?)",
                             (self._hash_token(token), csrf, now + self.SESSION_SECONDS))
        return token, csrf

    def verify_session(self, token, now=None):
        if not isinstance(token, str) or len(token) < 32 or len(token) > 128:
            return None
        now = int(time.time() if now is None else now)
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT csrf,expires_at FROM admin_sessions WHERE token_hash=?",
                               (self._hash_token(token),)).fetchone()
        return row[0] if row and row[1] >= now else None

    def logout(self, token):
        if not isinstance(token, str):
            return
        with closing(self._connect()) as conn:
            with conn:
                conn.execute("DELETE FROM admin_sessions WHERE token_hash=?", (self._hash_token(token),))

    def change_password(self, old, new):
        if not self.authenticate("admin", old) or not isinstance(new, str) or len(new) < 12:
            raise ValueError("Current password invalid or new password shorter than 12 characters.")
        salt = os.urandom(16)
        with closing(self._connect()) as conn:
            with conn:
                conn.execute("UPDATE admin_account SET salt=?,password_hash=? WHERE username='admin'",
                             (salt, self._digest(new, salt)))
                conn.execute("DELETE FROM admin_sessions")

    def _cipher(self, create=False):
        if create and not self.key_path.exists():
            key = Fernet.generate_key()
            try:
                fd = os.open(self.key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                with os.fdopen(fd, "wb") as file:
                    file.write(key)
        if not self.key_path.is_file():
            raise RuntimeError("Missing encryption key file for saved Groq key.")
        return Fernet(self.key_path.read_bytes())

    def save_groq_key(self, key):
        if not isinstance(key, str) or not key.startswith("gsk_") or len(key) < 20:
            raise ValueError("Invalid Groq key format.")
        encrypted = self._cipher(create=True).encrypt(key.strip().encode())
        with closing(self._connect()) as conn:
            with conn:
                conn.execute("INSERT OR REPLACE INTO admin_secrets VALUES (?,?)", ("groq", encrypted))

    def load_groq_key(self):
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT encrypted_value FROM admin_secrets WHERE name='groq'").fetchone()
        if not row:
            return ""
        try:
            return self._cipher().decrypt(row[0]).decode()
        except (InvalidToken, ValueError) as exc:
            raise RuntimeError("Saved Groq key cannot be decrypted; check encryption key file.") from exc
