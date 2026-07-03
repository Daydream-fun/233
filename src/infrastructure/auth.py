from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass, field
from typing import Optional

import structlog

logger = structlog.get_logger("avv2.auth")

_JWT_SECRET_ENV = "AVV_JWT_SECRET"
_JWT_SECRET_FILE = "jwt.secret"
_DEFAULT_TOKEN_TTL = 86400
_DEFAULT_REFRESH_TTL = 604800


@dataclass
class AuthToken:
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int = _DEFAULT_TOKEN_TTL
    must_change_password: bool = False
    role: str = "admin"


@dataclass
class _TokenEntry:
    username: str
    token_hash: str
    expires_at: float
    scope: str = "full"
    role: str = "admin"


class AuthService:

    _DEFAULT_PASSWORD = "admin"

    def __init__(
        self,
        jwt_secret: Optional[str] = None,
        token_ttl: int = _DEFAULT_TOKEN_TTL,
        refresh_ttl: int = _DEFAULT_REFRESH_TTL,
    ) -> None:
        self._jwt_secret = jwt_secret or self._resolve_secret()
        self._token_ttl = token_ttl
        self._refresh_ttl = refresh_ttl
        self._users: dict[str, str] = {}
        self._tokens: dict[str, _TokenEntry] = {}
        self._refresh_tokens: dict[str, _TokenEntry] = {}
        self._password_changed: dict[str, bool] = {}

    def _resolve_secret(self) -> str:
        env_secret = os.getenv(_JWT_SECRET_ENV)
        if env_secret:
            return env_secret
        secret_file = os.path.join(os.getenv("AVV_SECRETS_DIR", "./secrets"), _JWT_SECRET_FILE)
        if os.path.exists(secret_file):
            with open(secret_file, "r", encoding="utf-8") as f:
                return f.read().strip()
        generated = secrets.token_hex(32)
        os.makedirs(os.path.dirname(secret_file), exist_ok=True)
        with open(secret_file, "w", encoding="utf-8") as f:
            f.write(generated)
        logger.info("auth.jwt_secret_generated", path=secret_file)
        return generated

    def register_user(self, username: str, password: str) -> None:
        pw_hash = self._hash_password(password)
        self._users[username] = pw_hash
        logger.info("auth.user_registered", username=username)

    def authenticate(self, username: str, password: str) -> Optional[AuthToken]:
        pw_hash = self._users.get(username)
        if pw_hash is None:
            logger.warning("auth.user_not_found", username=username)
            return None
        if not self._verify_password(password, pw_hash):
            logger.warning("auth.invalid_password", username=username)
            return None

        must_change = (
            not self._password_changed.get(username, False)
            and password == self._DEFAULT_PASSWORD
        )

        access_token = secrets.token_hex(32)
        refresh_token = secrets.token_hex(32)
        now = time.time()

        self._tokens[access_token] = _TokenEntry(
            username=username,
            token_hash=self._hash_token(access_token),
            expires_at=now + self._token_ttl,
            role="admin",
        )
        self._refresh_tokens[refresh_token] = _TokenEntry(
            username=username,
            token_hash=self._hash_token(refresh_token),
            expires_at=now + self._refresh_ttl,
            role="admin",
        )

        logger.info("auth.authenticated", username=username)
        return AuthToken(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=self._token_ttl,
            must_change_password=must_change,
            role="admin",
        )

    def validate_token(self, token: str) -> Optional[str]:
        entry = self._tokens.get(token)
        if entry is None:
            return None
        if time.time() > entry.expires_at:
            del self._tokens[token]
            return None
        return entry.username

    def refresh_access_token(self, refresh_token: str) -> Optional[AuthToken]:
        entry = self._refresh_tokens.get(refresh_token)
        if entry is None:
            return None
        if time.time() > entry.expires_at:
            del self._refresh_tokens[refresh_token]
            return None

        username = entry.username
        del self._refresh_tokens[refresh_token]

        access_token = secrets.token_hex(32)
        new_refresh_token = secrets.token_hex(32)
        now = time.time()

        self._tokens[access_token] = _TokenEntry(
            username=username,
            token_hash=self._hash_token(access_token),
            expires_at=now + self._token_ttl,
            role="admin",
        )
        self._refresh_tokens[new_refresh_token] = _TokenEntry(
            username=username,
            token_hash=self._hash_token(new_refresh_token),
            expires_at=now + self._refresh_ttl,
            role="admin",
        )

        return AuthToken(
            access_token=access_token,
            refresh_token=new_refresh_token,
            expires_in=self._token_ttl,
            role="admin",
        )

    def revoke_token(self, token: str) -> bool:
        if token in self._tokens:
            del self._tokens[token]
            return True
        if token in self._refresh_tokens:
            del self._refresh_tokens[token]
            return True
        return False

    def change_password(self, username: str, old_password: str, new_password: str) -> bool:
        pw_hash = self._users.get(username)
        if pw_hash is None:
            return False
        if not self._verify_password(old_password, pw_hash):
            return False
        if new_password == self._DEFAULT_PASSWORD:
            return False
        if len(new_password) < 8:
            return False
        self._users[username] = self._hash_password(new_password)
        self._password_changed[username] = True
        logger.info("auth.password_changed", username=username)
        return True

    def _hash_password(self, password: str) -> str:
        salt = secrets.token_hex(16)
        pw_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000
        )
        return f"{salt}:{pw_hash.hex()}"

    def _verify_password(self, password: str, stored_hash: str) -> bool:
        try:
            salt, hex_hash = stored_hash.split(":", 1)
            pw_hash = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000
            )
            return hmac.compare_digest(pw_hash.hex(), hex_hash)
        except Exception:
            return False

    def _hash_token(self, token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()