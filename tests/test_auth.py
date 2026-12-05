import hashlib
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from threading import Barrier
import time
import unittest
from unittest.mock import patch

from audio_station import auth
from audio_station.station import read_json, save_json


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.state = Path(state.name)
        iterations = patch.object(auth, "ITERATIONS", 1_000)
        iterations.start()
        self.addCleanup(iterations.stop)

    def test_setup_accepts_eight_characters_once(self):
        account = auth.Authentication(self.state)
        self.assertTrue(account.status("")["setupRequired"])
        self.assertFalse(account.initial_path.exists())
        password = secrets.token_urlsafe(6)
        with self.assertRaises(auth.AuthError) as invalid:
            account.setup("salon", password[:-1])
        self.assertEqual(invalid.exception.code, "invalid_password")
        self.assertFalse(account.path.exists())

        # An installation that has never been configured may still have the old code.
        account.initial_path.write_text(secrets.token_urlsafe(18), encoding="ascii")
        token = account.setup("salon", password)
        self.assertFalse(account.initial_path.exists())
        self.assertTrue(account.status(token)["authenticated"])
        self.assertFalse(account.status(token)["setupRequired"])
        self.assertEqual(account.status(token)["username"], "salon")
        with self.assertRaises(auth.AuthError) as existing:
            account.setup("autre", secrets.token_urlsafe(6))
        self.assertEqual(existing.exception.code, "account_already_configured")
        self.assertTrue(account.status(account.login("salon", password, "127.0.0.1"))["authenticated"])

    def test_concurrent_setup_creates_one_account(self):
        account = auth.Authentication(self.state)
        start = Barrier(2)

        def claim(name):
            start.wait(timeout=2)
            try:
                token = account.setup(name, secrets.token_urlsafe(6))
                return account.status(token)["username"]
            except auth.AuthError as error:
                self.assertEqual(error.code, "account_already_configured")
                return None

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(claim, ["salon", "cuisine"]))
        self.assertEqual(sum(name is not None for name in results), 1)
        self.assertIn(read_json(account.path)["username"], results)

    def test_legacy_account_and_remembered_session_survive_upgrade(self):
        password = secrets.token_urlsafe(12)
        token = secrets.token_urlsafe(32)
        salt = secrets.token_bytes(16)
        save_json(self.state / "credentials.json", {
            "algorithm": "pbkdf2-sha256",
            "salt": salt.hex(),
            "hash": hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 1_000).hex(),
            "iterations": 1_000,
            "remembered": {hashlib.sha256(token.encode()).hexdigest(): int(time.time()) + 600},
        })
        account = auth.Authentication(self.state)
        self.assertEqual(account.status(token)["username"], "station")
        self.assertTrue(account.status(token)["remember"])
        self.assertFalse(account.status(token)["setupRequired"])
        self.assertTrue(account.status(account.login("station", password, "127.0.0.1"))["authenticated"])

        changed = account.change_account(token, password, "127.0.0.1", username="salon")
        reloaded = auth.Authentication(self.state)
        self.assertFalse(reloaded.status(token)["authenticated"])
        self.assertTrue(reloaded.status(changed)["remember"])
        self.assertEqual(reloaded.status(changed)["username"], "salon")
        self.assertEqual(reloaded.status("")["username"], "station")
        self.assertTrue(reloaded.status(reloaded.login("salon", password, "127.0.0.1"))["authenticated"])
        with self.assertRaises(auth.AuthError):
            reloaded.login("station", password, "127.0.0.1")

        short_password = secrets.token_urlsafe(6)
        new_session = reloaded.change_password(changed, password, short_password, "127.0.0.1")
        self.assertFalse(reloaded.status(changed)["authenticated"])
        self.assertTrue(reloaded.status(new_session)["authenticated"])
        self.assertTrue(reloaded.status(reloaded.login("salon", short_password, "127.0.0.1"))["authenticated"])
