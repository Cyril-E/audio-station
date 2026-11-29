from collections import deque
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie
import logging
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time

from .station import read_json, save_json


LOG = logging.getLogger(__name__)
USERNAME = "station"
COOKIE_NAME = "audio_station_session"
SESSION_SECONDS = 12 * 60 * 60
REMEMBER_SECONDS = 365 * 24 * 60 * 60
SESSION_LIMIT = 32
PASSWORD_MIN = 12
PASSWORD_MAX = 256
ITERATIONS = 600_000
ATTEMPT_WINDOW = 60
PEER_ATTEMPTS = 6
TOTAL_ATTEMPTS = 48


class AuthError(ValueError):
    def __init__(self, message, status, code):
        super().__init__(message)
        self.status = status
        self.code = code


def session_token(header):
    cookie = SimpleCookie()
    try:
        cookie.load(header)
    except CookieError:
        return ""
    entry = cookie.get(COOKIE_NAME)
    return entry.value if entry and len(entry.value) == 43 else ""


def session_cookie(token, secure=False, *, remember=False):
    cookie = SimpleCookie()
    cookie[COOKIE_NAME] = token
    entry = cookie[COOKIE_NAME]
    entry["path"] = "/"
    entry["max-age"] = (REMEMBER_SECONDS if remember else SESSION_SECONDS) if token else 0
    entry["httponly"] = True
    entry["samesite"] = "Strict"
    if secure:
        entry["secure"] = True
    return entry.OutputString()


def _password_bytes(value):
    if isinstance(value, str) and 0 < len(value) <= PASSWORD_MAX:
        try:
            return value.encode("utf-8")
        except UnicodeEncodeError:
            pass
    return b""


def _derive(password, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", password, salt, iterations)


def _token_digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _initial_password(path):
    try:
        code = path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        code = secrets.token_urlsafe(18)
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent,
                                         delete=False) as pending:
            try:
                pending.write(code + "\n")
                pending.flush()
                os.fsync(pending.fileno())
                os.link(pending.name, path)
            except FileExistsError:
                code = path.read_text(encoding="ascii").strip()
            finally:
                Path(pending.name).unlink(missing_ok=True)
    if not code:
        raise RuntimeError("Le fichier du mot de passe initial est vide.")
    return code.encode("ascii")


class Authentication:
    def __init__(self, state_dir):
        self.lock = threading.Lock()
        self.path = state_dir / "credentials.json"
        self.initial_path = state_dir / "access-code"
        self.sessions = {}
        self.remembered = {}
        self.failures = deque()
        self.credentials = None
        self.initial = None

        if self.path.exists():
            data = read_json(self.path)
            if data["algorithm"] != "pbkdf2-sha256":
                raise RuntimeError("Format du mot de passe de la station inconnu.")
            salt = bytes.fromhex(data["salt"])
            digest = bytes.fromhex(data["hash"])
            iterations = data["iterations"]
            if len(salt) != 16 or len(digest) != 32 or not 1 <= iterations <= 2_000_000:
                raise RuntimeError("Les identifiants de la station sont incomplets.")
            self.credentials = salt, digest, iterations
            remembered = data.get("remembered")
            if isinstance(remembered, dict):
                now = time.time()
                valid = ((key, expiry) for key, expiry in remembered.items()
                         if len(key) == 64 and all(char in "0123456789abcdef" for char in key)
                         and type(expiry) is int and expiry > now)
                self.remembered = dict(sorted(valid, key=lambda item: item[1])[-SESSION_LIMIT:])
            self._retire_initial()
        else:
            self.initial = _initial_password(self.initial_path)

    def _retire_initial(self):
        try:
            self.initial_path.unlink(missing_ok=True)
        except OSError:
            LOG.warning("Impossible de retirer le fichier du mot de passe initial.")

    def _session(self, token):
        expiry = self.sessions.get(token)
        if expiry is not None and expiry > time.monotonic():
            return True, False
        self.sessions.pop(token, None)
        valid = bool(token and self.remembered.get(_token_digest(token), 0) > time.time())
        return valid, valid

    def status(self, token):
        with self.lock:
            authenticated, remember = self._session(token)
            return {
                "authenticated": authenticated,
                "passwordChangeRequired": authenticated and self.credentials is None,
                "remember": remember,
                "demo": False,
                "username": USERNAME,
            }

    def _new_session(self):
        now = time.monotonic()
        self.sessions = {token: expiry for token, expiry in self.sessions.items() if now < expiry}
        if len(self.sessions) >= SESSION_LIMIT:
            del self.sessions[next(iter(self.sessions))]
        token = secrets.token_urlsafe(32)
        self.sessions[token] = now + SESSION_SECONDS
        return token

    def _store(self, credentials, remembered):
        salt, digest, rounds = credentials
        save_json(self.path, {
            "algorithm": "pbkdf2-sha256", "salt": salt.hex(), "hash": digest.hex(),
            "iterations": rounds, "remembered": remembered,
        })
        self.credentials = credentials
        self.remembered = remembered

    def remember_session(self, token, enabled):
        with self.lock:
            if not self._session(token)[0]:
                raise AuthError("Connectez-vous à la station.", 401, "authentication_required")
            if self.credentials is None:
                raise AuthError("Modifiez le mot de passe initial pour utiliser la station.",
                                403, "password_change_required")
            if not isinstance(enabled, bool):
                raise AuthError("Indiquez si cet appareil doit rester connecté.", 400, "invalid_remember")

            now = time.time()
            current = _token_digest(token)
            remembered = {key: expiry for key, expiry in self.remembered.items()
                          if expiry > now and key != current}
            persistent = secrets.token_urlsafe(32) if enabled else None
            if persistent:
                remembered[_token_digest(persistent)] = int(now) + REMEMBER_SECONDS
                if len(remembered) > SESSION_LIMIT:
                    del remembered[min(remembered, key=remembered.get)]
            if remembered != self.remembered:
                self._store(self.credentials, remembered)
            self.sessions.pop(token, None)
            return persistent or self._new_session()

    def _verify(self, value, peer):
        now = time.monotonic()
        while self.failures and self.failures[0][0] <= now - ATTEMPT_WINDOW:
            self.failures.popleft()
        if len(self.failures) >= TOTAL_ATTEMPTS or sum(ip == peer for _, ip in self.failures) >= PEER_ATTEMPTS:
            raise AuthError("Trop de tentatives. Réessayez dans une minute.", 429, "too_many_attempts")

        password = _password_bytes(value)
        if password and self.credentials is None:
            valid = hmac.compare_digest(self.initial, password)
        elif password:
            salt, digest, rounds = self.credentials
            valid = hmac.compare_digest(digest, _derive(password, salt, rounds))
        else:
            valid = False
        if not valid:
            self.failures.append((time.monotonic(), peer))
        return valid

    def login(self, username, password, peer):
        with self.lock:
            if not self._verify(password if username == USERNAME else None, peer):
                raise AuthError("Identifiant ou mot de passe incorrect.", 401, "invalid_credentials")
            return self._new_session()

    def change_password(self, token, current, new, peer):
        with self.lock:
            authenticated, remember = self._session(token)
            if not authenticated:
                raise AuthError("Connectez-vous à la station.", 401, "authentication_required")
            password = _password_bytes(new)
            if not password or len(new) < PASSWORD_MIN or not new.strip():
                raise AuthError(f"Choisissez un mot de passe de {PASSWORD_MIN} à {PASSWORD_MAX} caractères.",
                                400, "invalid_password")
            if not self._verify(current, peer):
                raise AuthError("Le mot de passe actuel est incorrect.", 400, "incorrect_password")
            if hmac.compare_digest(_password_bytes(current), password):
                raise AuthError("Choisissez un mot de passe différent.", 400, "invalid_password")

            salt = secrets.token_bytes(16)
            digest = _derive(password, salt, ITERATIONS)
            persistent = secrets.token_urlsafe(32) if remember else None
            remembered = {_token_digest(persistent): int(time.time()) + REMEMBER_SECONDS} if persistent else {}
            self._store((salt, digest, ITERATIONS), remembered)
            self.initial = None
            self.sessions.clear()
            self.failures.clear()
            self._retire_initial()
            return persistent or self._new_session()

    def logout(self, token):
        with self.lock:
            digest = _token_digest(token)
            if digest in self.remembered:
                self._store(self.credentials, {key: expiry for key, expiry in self.remembered.items() if key != digest})
            self.sessions.pop(token, None)
