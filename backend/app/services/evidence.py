import base64
import os
from pathlib import Path

from app.core.config import settings
from app.core.crypto import decode_aes256_key, decrypt_bytes, encrypt_bytes


class EvidenceEncryptionUnavailable(RuntimeError):
    pass


def _key() -> bytes:
    if not settings.audio_encryption_key:
        raise EvidenceEncryptionUnavailable("Audio encryption is not configured.")
    try:
        return decode_aes256_key(settings.audio_encryption_key.get_secret_value())
    except ValueError as exc:
        raise EvidenceEncryptionUnavailable(str(exc)) from exc


def encrypt_evidence(payload: bytes, evidence_id: str) -> tuple[str, int]:
    key = _key()
    storage_dir = Path(settings.evidence_storage_dir).resolve()
    storage_dir.mkdir(parents=True, exist_ok=True)
    name = f"{evidence_id}.aesgcm"
    destination = storage_dir / name
    if destination.parent != storage_dir:
        raise ValueError("Invalid evidence storage key.")
    ciphertext = encrypt_bytes(payload, key, evidence_id.encode("utf-8"))
    temporary = destination.with_suffix(".tmp")
    with temporary.open("wb") as output:
        output.write(ciphertext)
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, destination)
    return name, len(ciphertext)


def decrypt_evidence(storage_key: str, evidence_id: str) -> bytes:
    key = _key()
    storage_dir = Path(settings.evidence_storage_dir).resolve()
    path = (storage_dir / storage_key).resolve()
    if path.parent != storage_dir or path.name != f"{evidence_id}.aesgcm":
        raise ValueError("Invalid evidence storage key.")
    ciphertext = path.read_bytes()
    return decrypt_bytes(ciphertext, key, evidence_id.encode("utf-8"))


def delete_evidence(storage_key: str) -> None:
    storage_dir = Path(settings.evidence_storage_dir).resolve()
    path = (storage_dir / storage_key).resolve()
    if path.parent != storage_dir:
        raise ValueError("Invalid evidence storage key.")
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def encrypt_device_token(token: str) -> str:
    if not settings.device_token_encryption_key:
        raise EvidenceEncryptionUnavailable("Device-token encryption is not configured.")
    key = decode_aes256_key(settings.device_token_encryption_key.get_secret_value())
    encrypted = encrypt_bytes(token.encode("utf-8"), key, b"hushguard-device-token")
    return base64.b64encode(encrypted).decode("ascii")


def decrypt_device_token(token_ciphertext: str) -> str:
    if not settings.device_token_encryption_key:
        raise EvidenceEncryptionUnavailable("Device-token encryption is not configured.")
    key = decode_aes256_key(settings.device_token_encryption_key.get_secret_value())
    encrypted = base64.b64decode(token_ciphertext, validate=True)
    return decrypt_bytes(encrypted, key, b"hushguard-device-token").decode("utf-8")
