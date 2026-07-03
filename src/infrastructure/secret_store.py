from __future__ import annotations

import json
import os
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Optional

import structlog

from src.infrastructure.crypto_utils import CryptoUtils

logger = structlog.get_logger("avv2.secret_store")

_DEFAULT_SECRETS_DIR = Path(os.getenv("AVV_SECRETS_DIR", "./secrets"))
_MASTER_KEY_ENV = "AVV_MASTER_KEY_PATH"
_MASTER_KEY_FILE = "master.key"


class ISecretStore(ABC):

    @abstractmethod
    def get(self, key: str) -> Optional[str]: ...

    @abstractmethod
    def set(self, key: str, value: str) -> None: ...

    @abstractmethod
    def delete(self, key: str) -> bool: ...

    @abstractmethod
    def list_keys(self) -> list[str]: ...

    @abstractmethod
    def get_all(self) -> Dict[str, str]: ...


class EncryptedFileStore(ISecretStore):

    def __init__(
        self,
        secrets_dir: Optional[str] = None,
        master_key_path: Optional[str] = None,
    ) -> None:
        self._secrets_dir = Path(secrets_dir) if secrets_dir else _DEFAULT_SECRETS_DIR
        self._master_key_path = Path(master_key_path) if master_key_path else self._resolve_master_key_path()
        self._master_key: Optional[bytes] = None
        self._cache: Dict[str, str] = {}
        self._loaded = False

    def _resolve_master_key_path(self) -> Path:
        env_path = os.getenv(_MASTER_KEY_ENV)
        if env_path:
            return Path(env_path)
        return self._secrets_dir / _MASTER_KEY_FILE

    def _ensure_master_key(self) -> bytes:
        if self._master_key is not None:
            return self._master_key

        if self._master_key_path.exists():
            self._master_key = self._master_key_path.read_bytes().strip()
            logger.info("secret_store.master_key_loaded", path=str(self._master_key_path))
            return self._master_key

        self._master_key = CryptoUtils.generate_key()
        self._secrets_dir.mkdir(parents=True, exist_ok=True)
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=str(self._secrets_dir), suffix=".tmp", prefix="master_"
        )
        try:
            with os.fdopen(tmp_fd, "wb") as f:
                f.write(self._master_key)
            os.replace(tmp_path, str(self._master_key_path))
        except Exception:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass
            raise
        logger.info("secret_store.master_key_generated", path=str(self._master_key_path))
        return self._master_key

    def _secrets_file(self) -> Path:
        return self._secrets_dir / "secrets.enc"

    def _load_all(self) -> Dict[str, str]:
        if self._loaded:
            return self._cache

        key = self._ensure_master_key()
        secrets_file = self._secrets_file()
        if secrets_file.exists():
            try:
                data = CryptoUtils.load_encrypted(str(secrets_file), key)
                self._cache = {k: str(v) for k, v in data.items()}
            except Exception as exc:
                logger.error("secret_store.load_failed", error=str(exc))
                self._cache = {}
        else:
            self._cache = {}

        self._loaded = True
        return self._cache

    def _save_all(self) -> None:
        key = self._ensure_master_key()
        secrets_file = self._secrets_file()
        self._secrets_dir.mkdir(parents=True, exist_ok=True)
        CryptoUtils.save_encrypted(str(secrets_file), self._cache, key)
        logger.debug("secret_store.saved", count=len(self._cache))

    def get(self, key: str) -> Optional[str]:
        data = self._load_all()
        return data.get(key)

    def set(self, key: str, value: str) -> None:
        self._load_all()
        self._cache[key] = value
        self._save_all()
        logger.info("secret_store.set", key=key)

    def delete(self, key: str) -> bool:
        self._load_all()
        if key not in self._cache:
            return False
        del self._cache[key]
        self._save_all()
        logger.info("secret_store.deleted", key=key)
        return True

    def list_keys(self) -> list[str]:
        return list(self._load_all().keys())

    def get_all(self) -> Dict[str, str]:
        return dict(self._load_all())

    def get_exchange_credentials(self, exchange: str = "okx") -> Dict[str, str]:
        prefix = f"{exchange}."
        data = self._load_all()
        result = {}
        for k, v in data.items():
            if k.startswith(prefix):
                field = k[len(prefix):]
                result[field] = v
        return result

    def set_exchange_credentials(
        self,
        exchange: str,
        api_key: str,
        secret: str,
        passphrase: str,
    ) -> None:
        self.set(f"{exchange}.api_key", api_key)
        self.set(f"{exchange}.secret", secret)
        self.set(f"{exchange}.passphrase", passphrase)
        logger.info("secret_store.exchange_credentials_set", exchange=exchange)


class EnvSecretStore(ISecretStore):

    def __init__(self, prefix: str = "AVV_SECRET_") -> None:
        self._prefix = prefix

    def get(self, key: str) -> Optional[str]:
        return os.getenv(f"{self._prefix}{key.upper()}")

    def set(self, key: str, value: str) -> None:
        os.environ[f"{self._prefix}{key.upper()}"] = value

    def delete(self, key: str) -> bool:
        env_key = f"{self._prefix}{key.upper()}"
        if env_key in os.environ:
            del os.environ[env_key]
            return True
        return False

    def list_keys(self) -> list[str]:
        return [
            k[len(self._prefix):].lower()
            for k in os.environ
            if k.startswith(self._prefix)
        ]

    def get_all(self) -> Dict[str, str]:
        return {
            k[len(self._prefix):].lower(): v
            for k, v in os.environ.items()
            if k.startswith(self._prefix)
        }


class CompositeSecretStore(ISecretStore):

    def __init__(self, stores: list[ISecretStore]) -> None:
        self._stores = stores

    def get(self, key: str) -> Optional[str]:
        for store in self._stores:
            value = store.get(key)
            if value is not None:
                return value
        return None

    def set(self, key: str, value: str) -> None:
        if self._stores:
            self._stores[0].set(key, value)

    def delete(self, key: str) -> bool:
        deleted = False
        for store in self._stores:
            if store.delete(key):
                deleted = True
        return deleted

    def list_keys(self) -> list[str]:
        keys = set()
        for store in self._stores:
            keys.update(store.list_keys())
        return sorted(keys)

    def get_all(self) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for store in reversed(self._stores):
            result.update(store.get_all())
        return result