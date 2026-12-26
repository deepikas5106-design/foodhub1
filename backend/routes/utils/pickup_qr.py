import base64
import hashlib
import hmac
import re
from datetime import timezone


_PICKUP_QR_PATTERN = re.compile(
    r"\Afoodredistribute://handover/([1-9][0-9]*)/([1-9][0-9]*)/([A-Za-z0-9_-]{43})\Z"
)


def create_pickup_token(delivery_id, donation_id, expires_at, secret_key):
    """Derive a reusable active token without persisting its raw payload."""
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    expiry_timestamp = int(expires_at.timestamp())
    message = (
        f"foodredistribute:handover:v1:"
        f"{delivery_id}:{donation_id}:{expiry_timestamp}"
    ).encode("ascii")
    key = secret_key.encode("utf-8") if isinstance(secret_key, str) else secret_key
    digest = hmac.new(key, message, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    return token, token_hash


def parse_pickup_payload(payload):
    if not isinstance(payload, str):
        return None

    match = _PICKUP_QR_PATTERN.fullmatch(payload.strip())
    if not match:
        return None

    return int(match.group(1)), int(match.group(2)), match.group(3)


def hash_pickup_token(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()
