"""Password hashing for the `users` table.

Pure standard library (hashlib's PBKDF2-HMAC-SHA256) — no Django or database
import, so it can be used from a migration (seeding demo accounts), from the
Django ORM store, and from tests, without requiring either Django or MySQL to
be installed. The encoded format is self-contained:

    pbkdf2_sha256$<iterations>$<salt (hex)>$<derived key (hex)>

A plaintext password is never stored or logged.
"""
import hashlib
import hmac
import os

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 390_000  # OWASP (2023) minimum recommendation for PBKDF2-HMAC-SHA256
SALT_BYTES = 16


def hash_password(password, *, iterations=ITERATIONS, salt=None):
    """Return an encoded hash safe to store in `users.password_hash`."""
    if not isinstance(password, str) or not password:
        raise ValueError("password must be a non-empty string")
    salt_bytes = bytes.fromhex(salt) if salt else os.urandom(SALT_BYTES)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, iterations)
    return f"{ALGORITHM}${iterations}${salt_bytes.hex()}${derived.hex()}"


def verify_password(password, encoded):
    """Constant-time check of `password` against a hash produced by `hash_password`."""
    if not isinstance(password, str) or not isinstance(encoded, str):
        return False
    parts = encoded.split("$")
    if len(parts) != 4 or parts[0] != ALGORITHM:
        return False
    try:
        iterations = int(parts[1])
        salt_bytes = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, iterations)
    return hmac.compare_digest(derived, expected)


if __name__ == "__main__":
    # Deterministic hashes for the demo seed accounts, used by migrations and canteen_pos_database.sql.
    # A fixed salt only for these two well-known public demo passwords, so the SQL file's INSERT values
    # are reproducible; hash_password() still generates a random salt for any real account.
    for username, password, salt in (
        ("mia.santos", "BayleafDemo1!", "a3f6e1c2b4d5f60718293a4b5c6d7e8f"),
        ("ana.reyes", "BayleafDemo1!", "7e8f9a0b1c2d3e4f5061728394a5b6c7"),
    ):
        print(username, hash_password(password, salt=salt))
