import ipaddress
import secrets
import string

ALPHABET = string.ascii_letters + string.digits
DEFAULT_SHORT_CODE_LENGTH = 6


def generate_short_code(length: int = DEFAULT_SHORT_CODE_LENGTH) -> str:
    """Generate a random alphanumeric short code."""
    if not isinstance(length, int) or length <= 0:
        raise ValueError("Short code length must be a positive integer")
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def get_client_ip(request) -> str | None:
    """Extract and validate the client IP address from request headers."""
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded_for:
        raw_ip = forwarded_for.split(",")[0].strip()
    else:
        raw_ip = (request.META.get("REMOTE_ADDR") or "").strip()

    if not raw_ip:
        return None

    try:
        return str(ipaddress.ip_address(raw_ip))
    except ValueError:
        return None
