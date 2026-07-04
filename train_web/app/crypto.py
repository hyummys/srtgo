import base64
import hashlib

from cryptography.fernet import Fernet

from .config import SECRET_KEY


def _derive_fernet_key(secret: str) -> bytes:
    digest = hashlib.sha256(secret.encode()).digest()
    return base64.urlsafe_b64encode(digest)


def encrypt(plaintext: str, secret: str) -> str:
    f = Fernet(_derive_fernet_key(secret))
    return f.encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str, secret: str) -> str:
    f = Fernet(_derive_fernet_key(secret))
    return f.decrypt(ciphertext.encode()).decode()


def encrypt_value(plaintext: str) -> str:
    """Convenience wrapper around encrypt() using the app-wide SECRET_KEY."""
    return encrypt(plaintext, SECRET_KEY)


def decrypt_value(ciphertext: str) -> str:
    """Convenience wrapper around decrypt() using the app-wide SECRET_KEY."""
    return decrypt(ciphertext, SECRET_KEY)
