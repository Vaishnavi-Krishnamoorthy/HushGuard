import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def decode_aes256_key(encoded: str) -> bytes:
    try:
        key = base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValueError("Encryption key must be valid base64.") from exc
    if len(key) != 32:
        raise ValueError("AES-256-GCM requires a 32-byte key.")
    return key


def encrypt_bytes(plaintext: bytes, key: bytes, associated_data: bytes = b"") -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, plaintext, associated_data)


def decrypt_bytes(ciphertext: bytes, key: bytes, associated_data: bytes = b"") -> bytes:
    if len(ciphertext) < 28:
        raise ValueError("Encrypted payload is truncated.")
    nonce, payload = ciphertext[:12], ciphertext[12:]
    return AESGCM(key).decrypt(nonce, payload, associated_data)
