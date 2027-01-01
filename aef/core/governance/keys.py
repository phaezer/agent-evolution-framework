"""The owner's signing key. The private half is stored encrypted, and only the passphrase opens it."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MIN_PASSPHRASE = 10


class WrongPassphrase(Exception):
    pass


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _wrap(passphrase: str, salt: bytes) -> ChaCha20Poly1305:
    return ChaCha20Poly1305(Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(passphrase.encode()))


class OwnerKey:
    def __init__(self, path: Path) -> None:
        self.path = path

    @property
    def exists(self) -> bool:
        return self.path.exists()

    def create(self, passphrase: str) -> str:
        """Make the key. Returns the database password sealed with it. Never replaces an existing key."""
        if len(passphrase) < MIN_PASSPHRASE:
            raise ValueError(f"Use at least {MIN_PASSPHRASE} characters.")
        private = Ed25519PrivateKey.generate()
        db_password = secrets.token_urlsafe(32)
        salt, nonce = os.urandom(16), os.urandom(12)
        sealed = _wrap(passphrase, salt).encrypt(nonce, json.dumps([_b64(private.private_bytes_raw()), db_password]).encode(), None)
        data = {"public": _b64(private.public_key().public_bytes_raw()), "salt": _b64(salt), "nonce": _b64(nonce), "sealed": _b64(sealed), "created": datetime.now(UTC).isoformat(timespec="seconds")}
        handle = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w") as file:
            json.dump(data, file, indent=2)
        return db_password

    def _data(self) -> dict[str, str]:
        return json.loads(self.path.read_text())

    def unlock(self, passphrase: str) -> tuple[Ed25519PrivateKey, str]:
        data = self._data()
        try:
            opened = _wrap(passphrase, base64.b64decode(data["salt"])).decrypt(base64.b64decode(data["nonce"]), base64.b64decode(data["sealed"]), None)
        except InvalidTag:
            raise WrongPassphrase("That passphrase does not open the owner key.") from None
        seed, db_password = json.loads(opened)
        return Ed25519PrivateKey.from_private_bytes(base64.b64decode(seed)), db_password

    def info(self) -> dict[str, str]:
        data = self._data()
        mark = hashlib.sha256(base64.b64decode(data["public"])).hexdigest()
        return {"fingerprint": " ".join(mark[i : i + 4] for i in range(0, 16, 4)), "created": data["created"]}

    def check(self, message: str, signature: str) -> bool:
        if not self.exists:
            return False
        try:
            Ed25519PublicKey.from_public_bytes(base64.b64decode(self._data()["public"])).verify(base64.b64decode(signature), message.encode())
        except (InvalidSignature, ValueError):
            return False
        return True


def sign(private: Ed25519PrivateKey, message: str) -> str:
    return _b64(private.sign(message.encode()))
