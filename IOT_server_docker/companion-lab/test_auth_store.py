import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from auth_store import AuthStore


class AuthStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "miu.sqlite3"
        env = patch.dict(os.environ, {"MIU_INITIAL_ADMIN_PASSWORD": "test-miu-admin"})
        env.start()
        self.addCleanup(env.stop)
        self.auth = AuthStore(self.path)

    def test_first_run_needs_password_existing_database_does_not(self):
        with patch.dict(os.environ, {"MIU_INITIAL_ADMIN_PASSWORD": ""}):
            self.assertTrue(AuthStore(self.path).authenticate("admin", "test-miu-admin"))
            with self.assertRaisesRegex(ValueError, "MIU_INITIAL_ADMIN_PASSWORD"):
                AuthStore(self.path.with_name("new.sqlite3"))

    def test_default_admin_is_hashed_and_password_change_revokes_session(self):
        self.assertTrue(self.auth.authenticate("admin", "test-miu-admin"))
        self.assertFalse(self.auth.authenticate("admin", "wrong"))
        with closing(sqlite3.connect(self.path)) as conn:
            stored = conn.execute("SELECT password_hash FROM admin_account").fetchone()[0]
        self.assertNotIn("test-miu-admin", stored)
        token, csrf = self.auth.new_session()
        self.assertEqual(self.auth.verify_session(token), csrf)
        self.auth.change_password("test-miu-admin", "longer-new-password")
        self.assertIsNone(self.auth.verify_session(token))
        self.assertFalse(AuthStore(self.path).authenticate("admin", "test-miu-admin"))
        self.assertTrue(AuthStore(self.path).authenticate("admin", "longer-new-password"))

    def test_login_session_survives_restart_and_expires(self):
        token, csrf = self.auth.new_session(now=1000)
        self.assertEqual(AuthStore(self.path).verify_session(token, now=1001), csrf)
        self.assertIsNone(self.auth.verify_session(token + "x", now=1001))
        self.assertIsNone(self.auth.verify_session(token, now=1000 + 12 * 3600 + 1))
        self.auth.logout(token)
        self.assertIsNone(self.auth.verify_session(token, now=1001))

    def test_groq_key_is_encrypted_and_persists(self):
        self.auth.save_groq_key("gsk_example_secret_1234567890")
        self.assertNotIn(b"gsk_example", self.path.read_bytes())
        self.assertEqual(AuthStore(self.path).load_groq_key(), "gsk_example_secret_1234567890")
        master = self.path.with_suffix(".fernet-key")
        self.assertTrue(master.is_file())
        if os.name != "nt":
            self.assertEqual(master.stat().st_mode & 0o077, 0)
        master.unlink()
        with self.assertRaisesRegex(RuntimeError, "encryption key"):
            AuthStore(self.path).load_groq_key()

    def test_empty_password_and_bad_secret_rejected(self):
        with self.assertRaises(ValueError):
            self.auth.change_password("test-miu-admin", "")
        with self.assertRaises(ValueError):
            self.auth.save_groq_key("not-a-groq-key")
