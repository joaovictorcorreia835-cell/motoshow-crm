import hashlib
import hmac
import os

def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 210_000).hex()
    return f'{salt}${digest}'

def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split('$', 1)
        value = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 210_000).hex()
        return hmac.compare_digest(value, digest)
    except ValueError:
        return False
