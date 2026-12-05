import re

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from rest_framework import serializers

from .models import Url, UrlClick

ALIAS_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
_url_validator = URLValidator(schemes=["http", "https"])


def is_valid_http_url(value: str) -> bool:
    """Return True if value is a syntactically valid http/https URL."""
    try:
        _url_validator(value)
        return True
    except DjangoValidationError:
        return False


class UrlSerializer(serializers.ModelSerializer):
    """Serialize a Url model using the camelCase fields expected by the frontend."""

    shortCode = serializers.CharField(source="short_code")
    originalUrl = serializers.CharField(source="original_url")
    createdAt = serializers.DateTimeField(source="created_at")
    expiresAt = serializers.DateTimeField(source="expires_at", allow_null=True)
    clickCount = serializers.IntegerField(source="click_count")
    customAlias = serializers.CharField(source="custom_alias", allow_null=True)

    class Meta:
        model = Url
        fields = [
            "id",
            "shortCode",
            "originalUrl",
            "createdAt",
            "expiresAt",
            "clickCount",
            "customAlias",
        ]


class CreateUrlRequestSerializer(serializers.Serializer):
    originalUrl = serializers.URLField()
    customAlias = serializers.CharField(
        required=False, allow_null=True, min_length=3, max_length=50
    )
    expiresAt = serializers.DateTimeField(required=False, allow_null=True)


class UpdateUrlRequestSerializer(serializers.Serializer):
    originalUrl = serializers.URLField()
    expiresAt = serializers.DateTimeField(required=False, allow_null=True)


class RecentClickSerializer(serializers.ModelSerializer):
    """Serialize individual click records using the exact keys read by App.tsx."""

    class Meta:
        model = UrlClick
        fields = ["id", "clicked_at", "ip_address", "user_agent", "referrer"]


class ReferrerCountSerializer(serializers.Serializer):
    referrer = serializers.CharField()
    clicks = serializers.IntegerField()


class UrlAnalyticsResponseSerializer(serializers.Serializer):
    shortCode = serializers.CharField()
    originalUrl = serializers.CharField()
    createdAt = serializers.DateTimeField()
    clickCount = serializers.IntegerField()
    lastClickedAt = serializers.DateTimeField(allow_null=True)
    topReferrers = ReferrerCountSerializer(many=True)
    recentClicks = RecentClickSerializer(many=True)
