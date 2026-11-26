import base64
import hashlib
import hmac
import json
import secrets
from typing import Any

from app.core.config import Settings
from app.core.time_utils import utc_now

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a random 16-byte salt."""
    salt_hex = secrets.token_hex(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt_hex),
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${salt_hex}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a scrypt hash in constant time."""
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    _, salt_hex, expected_hex = parts
    try:
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return False
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return hmac.compare_digest(derived.hex(), expected_hex)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def create_access_token(
    *,
    user_id: str,
    email: str,
    name: str,
    role: str,
    settings: Settings,
) -> str:
    """Sign a compact HS256 JWT access token."""
    now_epoch = int(utc_now().timestamp())
    exp_epoch = now_epoch + max(1, settings.auth_access_token_expire_minutes) * 60
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "email": email,
        "name": name,
        "role": role,
        "iat": now_epoch,
        "exp": exp_epoch,
    }
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    )
    signature = hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{signing_input}.{_b64url_encode(signature)}"


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Validate HS256 JWT signature and expiration, returning claims."""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed bearer token.")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}"
    expected_sig = hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
        header_raw = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload_raw = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid token encoding.") from exc

    if not isinstance(header_raw, dict) or header_raw.get("alg") != "HS256":
        raise ValueError("Unsupported token algorithm.")
    if not hmac.compare_digest(expected_sig, provided_sig):
        raise ValueError("Invalid token signature.")
    if not isinstance(payload_raw, dict):
        raise ValueError("Invalid token claims.")

    exp = payload_raw.get("exp")
    if not isinstance(exp, int) or int(utc_now().timestamp()) >= exp:
        raise ValueError("Token has expired.")
    return payload_raw
