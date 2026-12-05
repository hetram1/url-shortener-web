from datetime import datetime, timedelta, timezone

import jwt
from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import User


def create_access_token(user: User) -> str:
    """Create a signed HS256 JWT access token for the given user."""
    now = datetime.now(timezone.utc)
    payload = {
        "userId": str(user.id),
        "email": user.email,
        "iat": now,
        "exp": now + timedelta(seconds=settings.JWT_EXPIRATION_SECONDS),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


class JWTAuthentication(BaseAuthentication):
    """Authenticate requests carrying an `Authorization: Bearer <token>` header."""

    def authenticate_header(self, request) -> str:
        # Returning a non-empty scheme makes DRF return 401 instead of 403.
        return "Bearer"

    def authenticate(self, request):
        auth_header = request.headers.get("Authorization")
        if not auth_header:
            return None

        parts = auth_header.split(" ")
        if len(parts) != 2 or parts[0] != "Bearer" or not parts[1]:
            raise AuthenticationFailed("Invalid authorization header")

        token = parts[1]
        try:
            payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
        except jwt.InvalidTokenError as exc:
            raise AuthenticationFailed("Invalid or expired token") from exc

        user_id = payload.get("userId")
        email = payload.get("email")
        if not user_id or not email:
            raise AuthenticationFailed("Invalid or expired token")

        try:
            user = User.objects.filter(id=int(user_id), is_active=True).first()
        except (TypeError, ValueError) as exc:
            raise AuthenticationFailed("Invalid or expired token") from exc

        if not user:
            raise AuthenticationFailed("Invalid or expired token")

        return (user, token)


class JWTAuthenticationScheme(OpenApiAuthenticationExtension):
    """OpenAPI schema definition for JWT Bearer authentication."""

    target_class = "accounts.authentication.JWTAuthentication"
    name = "bearerAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
        }
