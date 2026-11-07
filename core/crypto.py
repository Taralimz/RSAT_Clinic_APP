"""Field encryption and keyed hashing for PII."""
import hashlib
import hmac

from cryptography.fernet import Fernet, MultiFernet
from django.conf import settings


def _cipher():
    return MultiFernet([Fernet(key) for key in settings.PII_ENCRYPTION_KEYS])


def encrypt(text):
    return _cipher().encrypt(text.encode()).decode()


def decrypt(token):
    return _cipher().decrypt(token.encode()).decode()


def keyed_hash(purpose, value):
    """Searchable fingerprint. Equal inputs give equal output, so equality is visible.

    The key matters: without it, a 13-digit ID could be brute-forced from its hash.
    """
    message = f"{purpose}:{value}".encode()
    return hmac.new(settings.PII_HASH_KEY.encode(), message, hashlib.sha256).hexdigest()
