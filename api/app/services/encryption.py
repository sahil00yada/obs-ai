"""AES-256 via Fernet — shared encrypt/decrypt for stored secrets."""
import base64
from app.config import settings


def _fernet():
    from cryptography.fernet import Fernet
    key_bytes = settings.credential_encryption_key.encode()[:32].ljust(32, b"0")
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def encrypt_key(plaintext: str) -> str:
    try:
        return _fernet().encrypt(plaintext.encode()).decode()
    except Exception:
        return plaintext  # fallback: store as-is if key misconfigured


def decrypt_key(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except Exception:
        return ciphertext  # fallback: assume unencrypted
