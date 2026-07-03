import json
from pathlib import Path

from cryptography.fernet import Fernet


class CryptoUtils:

    @staticmethod
    def generate_key() -> bytes:
        return Fernet.generate_key()

    @staticmethod
    def encrypt(plaintext: str, key: bytes) -> str:
        f = Fernet(key)
        return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    @staticmethod
    def decrypt(ciphertext: str, key: bytes) -> str:
        f = Fernet(key)
        return f.decrypt(ciphertext.encode("utf-8")).decode("utf-8")

    @staticmethod
    def save_encrypted(filepath: str, data: dict, key: bytes) -> None:
        f = Fernet(key)
        plaintext = json.dumps(data, ensure_ascii=False)
        encrypted = f.encrypt(plaintext.encode("utf-8"))
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encrypted)

    @staticmethod
    def load_encrypted(filepath: str, key: bytes) -> dict:
        f = Fernet(key)
        path = Path(filepath)
        encrypted = path.read_bytes()
        plaintext = f.decrypt(encrypted).decode("utf-8")
        return json.loads(plaintext)