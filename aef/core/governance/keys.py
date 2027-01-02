"""The owner's signing key. The private half is stored encrypted. The passphrase opens it, and so does each passkey the owner added."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MIN_PASSPHRASE = 10
MAX_PASSKEYS = 10


class WrongPassphrase(Exception):
    pass


@dataclass(frozen=True)
class Passkey:
    """What the browser returns after a fingerprint or a touch: which passkey, and the secret only that passkey can make."""

    id: str
    secret: str


Unlock = str | Passkey


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _wrap(passphrase: str, salt: bytes) -> ChaCha20Poly1305:
    return ChaCha20Poly1305(Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(passphrase.encode()))


def _wrap_passkey(secret: str) -> ChaCha20Poly1305:
    try:
        raw = bytes.fromhex(secret)
    except ValueError:
        raw = b""
    if len(raw) != 32:
        raise ValueError("The passkey gave no usable secret.")
    # The secret is random already, so it needs no slow function.
    return ChaCha20Poly1305(HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"aef owner key").derive(raw))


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
        # pi-lens-ignore: python-path-traversal -- the owner key at its fixed place, and it must not exist yet
        handle = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w") as file:
            json.dump(data, file, indent=2)
        return db_password

    def _data(self) -> dict[str, Any]:
        # pi-lens-ignore: unchecked-throwing-call-python -- without a readable key nothing may go on
        return json.loads(self.path.read_text())

    def _write(self, data: dict[str, Any]) -> None:
        """Replace the file in one step, so a crash never leaves half a key."""
        new = self.path.with_suffix(".new")
        new.unlink(missing_ok=True)
        # pi-lens-ignore: python-path-traversal -- a fixed name beside the owner key
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            json.dump(data, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(new, self.path)

    def _open(self, unlock: Unlock) -> bytes:
        data = self._data()
        if isinstance(unlock, Passkey):
            box = next((p for p in data.get("passkeys", []) if p["id"] == unlock.id), None)
            if box is None:
                raise WrongPassphrase("That passkey was not added to this key.")
            cipher, bound = _wrap_passkey(unlock.secret), f"{data['public']} {unlock.id}".encode()
        else:
            box, cipher, bound = data, _wrap(unlock, base64.b64decode(data["salt"])), None
        try:
            opened = cipher.decrypt(base64.b64decode(box["nonce"]), base64.b64decode(box["sealed"]), bound)
        except InvalidTag:
            raise WrongPassphrase(f"That {'passkey' if bound else 'passphrase'} does not open the owner key.") from None
        # pi-lens-ignore: unchecked-throwing-call-python -- this was decrypted and verified just above, and AEF wrote it
        private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(json.loads(opened)[0]))
        if _b64(private.public_key().public_bytes_raw()) != data["public"]:
            raise WrongPassphrase("The key file was altered: its two halves do not belong together.")
        return opened

    def unlock(self, unlock: Unlock) -> tuple[Ed25519PrivateKey, str]:
        # pi-lens-ignore: unchecked-throwing-call-python -- this was decrypted and verified, and AEF wrote it
        seed, db_password = json.loads(self._open(unlock))
        return Ed25519PrivateKey.from_private_bytes(base64.b64decode(seed)), db_password

    def passkeys(self) -> list[dict[str, str]]:
        """What the page needs to ask for a passkey. Nothing here is secret."""
        return [{k: p[k] for k in ("id", "input", "added")} for p in self._data().get("passkeys", [])] if self.exists else []

    def add_passkey(self, unlock: Unlock, passkey: Passkey, prf_input: str) -> None:
        opened, data = self._open(unlock), self._data()
        known = data.get("passkeys", [])
        if any(p["id"] == passkey.id for p in known):
            raise ValueError("That passkey is already added.")
        if len(known) >= MAX_PASSKEYS:
            raise ValueError(f"At most {MAX_PASSKEYS} passkeys. Remove one first.")
        nonce = os.urandom(12)
        sealed = _wrap_passkey(passkey.secret).encrypt(nonce, opened, f"{data['public']} {passkey.id}".encode())
        entry = {"id": passkey.id, "input": prf_input, "nonce": _b64(nonce), "sealed": _b64(sealed), "added": datetime.now(UTC).isoformat(timespec="seconds")}
        self._write(data | {"passkeys": [*known, entry]})

    def remove_passkey(self, unlock: Unlock, passkey_id: str) -> None:
        self._open(unlock)
        data = self._data()
        left = [p for p in data.get("passkeys", []) if p["id"] != passkey_id]
        if len(left) == len(data.get("passkeys", [])):
            raise ValueError("No such passkey.")
        self._write(data | {"passkeys": left})

    def set_passphrase(self, unlock: Unlock, new: str) -> None:
        """The signing key stays the same, so earlier approvals stay valid."""
        if len(new) < MIN_PASSPHRASE:
            raise ValueError(f"Use at least {MIN_PASSPHRASE} characters.")
        opened = self._open(unlock)
        salt, nonce = os.urandom(16), os.urandom(12)
        self._write(self._data() | {"salt": _b64(salt), "nonce": _b64(nonce), "sealed": _b64(_wrap(new, salt).encrypt(nonce, opened, None))})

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
