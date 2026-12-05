from datetime import datetime, timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max, TextField, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponseRedirect
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .cache import cache_url, get_cached_url, invalidate_cached_url
from .models import Url, UrlClick
from .rate_limit import check_rate_limit
from .serializers import (
    ALIAS_PATTERN,
    CreateUrlRequestSerializer,
    RecentClickSerializer,
    UpdateUrlRequestSerializer,
    UrlAnalyticsResponseSerializer,
    UrlSerializer,
    is_valid_http_url,
)
from .utils import generate_short_code, get_client_ip

MAX_COLLISION_RETRIES = 5


def _parse_iso_datetime(raw_value: str) -> datetime | None:
    """Parse an ISO-8601 datetime string (including 'Z' suffix) into a UTC-aware datetime."""
    try:
        parsed = datetime.fromisoformat(raw_value.replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_timezone.utc)
    return parsed


def _parse_int_query_param(raw_value: str | None, default: int) -> int | None:
    """Parse a strict base-10 integer query parameter, returning None if invalid."""
    if raw_value is None:
        return default
    stripped = raw_value.strip()
    if not stripped:
        return None
    try:
        return int(stripped)
    except ValueError:
        return None


def _record_click(url_id: int, request) -> bool:
    """Insert a UrlClick event and increment Url.click_count atomically."""
    try:
        with transaction.atomic():
            updated = Url.objects.filter(id=url_id).update(
                click_count=F("click_count") + 1
            )
            if updated == 0:
                return False

            UrlClick.objects.create(
                url_id=url_id,
                ip_address=get_client_ip(request),
                user_agent=request.META.get("HTTP_USER_AGENT") or None,
                referrer=request.META.get("HTTP_REFERER") or None,
            )
        return True
    except IntegrityError:
        return False


class HealthCheckView(APIView):
    """Health check endpoint."""

    @extend_schema(tags=["Health"], responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        return Response(
            {"status": "ok", "service": "url-shortener"},
            status=status.HTTP_200_OK,
        )


class UrlListCreateView(APIView):
    """List the authenticated user's short URLs or create a new one."""

    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["URLs"], responses={200: UrlSerializer(many=True)})
    def get(self, request):
        limit = _parse_int_query_param(request.query_params.get("limit"), 20)
        offset = _parse_int_query_param(request.query_params.get("offset"), 0)

        if limit is None or limit < 1 or limit > 100:
            return Response(
                {"error": "limit must be an integer between 1 and 100"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if offset is None or offset < 0:
            return Response(
                {"error": "offset must be a non-negative integer"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = Url.objects.filter(user=request.user).order_by("-created_at")
        total = queryset.count()
        urls = queryset[offset : offset + limit]

        return Response(
            {
                "urls": UrlSerializer(urls, many=True).data,
                "pagination": {
                    "limit": limit,
                    "offset": offset,
                    "count": total,
                },
            },
            status=status.HTTP_200_OK,
        )

    @extend_schema(
        tags=["URLs"],
        request=CreateUrlRequestSerializer,
        responses={201: UrlSerializer},
    )
    def post(self, request):
        rate_result = check_rate_limit(get_client_ip(request))
        rate_headers = {
            "X-RateLimit-Limit": str(rate_result["limit"]),
            "X-RateLimit-Remaining": str(rate_result["remaining"]),
        }

        if not rate_result["allowed"]:
            rate_headers["Retry-After"] = str(rate_result["retry_after"])
            return Response(
                {
                    "error": "Too many URL creation requests",
                    "retryAfter": rate_result["retry_after"],
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                headers=rate_headers,
            )

        if not isinstance(request.data, dict):
            return Response(
                {"error": "Invalid request body"},
                status=status.HTTP_400_BAD_REQUEST,
                headers=rate_headers,
            )

        raw_original_url = request.data.get("originalUrl")
        raw_custom_alias = request.data.get("customAlias")
        raw_expires_at = request.data.get("expiresAt")

        if not isinstance(raw_original_url, str) or not raw_original_url.strip():
            return Response(
                {"error": "Invalid request body"},
                status=status.HTTP_400_BAD_REQUEST,
                headers=rate_headers,
            )

        original_url = raw_original_url.strip()
        if not is_valid_http_url(original_url):
            return Response(
                {"error": "Invalid request body"},
                status=status.HTTP_400_BAD_REQUEST,
                headers=rate_headers,
            )

        custom_alias = None
        if raw_custom_alias is not None:
            if not isinstance(raw_custom_alias, str):
                return Response(
                    {"error": "Invalid request body"},
                    status=status.HTTP_400_BAD_REQUEST,
                    headers=rate_headers,
                )
            trimmed_alias = raw_custom_alias.strip()
            if (
                len(trimmed_alias) < 3
                or len(trimmed_alias) > 50
                or not ALIAS_PATTERN.match(trimmed_alias)
            ):
                return Response(
                    {"error": "Invalid request body"},
                    status=status.HTTP_400_BAD_REQUEST,
                    headers=rate_headers,
                )
            custom_alias = trimmed_alias

        expires_at = None
        if raw_expires_at is not None:
            if not isinstance(raw_expires_at, str):
                return Response(
                    {"error": "Invalid request body"},
                    status=status.HTTP_400_BAD_REQUEST,
                    headers=rate_headers,
                )
            expires_at = _parse_iso_datetime(raw_expires_at)
            if expires_at is None:
                return Response(
                    {"error": "Invalid request body"},
                    status=status.HTTP_400_BAD_REQUEST,
                    headers=rate_headers,
                )
            if expires_at <= timezone.now():
                return Response(
                    {"error": "Expiration date must be in the future"},
                    status=status.HTTP_400_BAD_REQUEST,
                    headers=rate_headers,
                )

        if custom_alias is not None:
            try:
                url = Url.objects.create(
                    short_code=custom_alias,
                    original_url=original_url,
                    expires_at=expires_at,
                    custom_alias=custom_alias,
                    user=request.user,
                )
            except IntegrityError:
                return Response(
                    {"error": "Custom alias is already in use"},
                    status=status.HTTP_400_BAD_REQUEST,
                    headers=rate_headers,
                )

            return Response(
                UrlSerializer(url).data,
                status=status.HTTP_201_CREATED,
                headers=rate_headers,
            )

        for _ in range(MAX_COLLISION_RETRIES):
            short_code = generate_short_code()
            try:
                url = Url.objects.create(
                    short_code=short_code,
                    original_url=original_url,
                    expires_at=expires_at,
                    custom_alias=None,
                    user=request.user,
                )
                return Response(
                    UrlSerializer(url).data,
                    status=status.HTTP_201_CREATED,
                    headers=rate_headers,
                )
            except IntegrityError:
                continue

        return Response(
            {"error": "Unable to generate a unique short code"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            headers=rate_headers,
        )


class UrlDetailView(APIView):
    """Update or delete an owned short URL by short code."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["URLs"],
        request=UpdateUrlRequestSerializer,
        responses={200: UrlSerializer},
    )
    def put(self, request, short_code: str):
        if not isinstance(request.data, dict):
            return Response(
                {"error": "originalUrl must be a string"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_original_url = request.data.get("originalUrl")
        raw_expires_at = request.data.get("expiresAt")

        if not isinstance(raw_original_url, str):
            return Response(
                {"error": "originalUrl must be a string"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        original_url = raw_original_url.strip()
        if not original_url:
            return Response(
                {"error": "Original URL is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not is_valid_http_url(original_url):
            return Response(
                {"error": "Original URL must be a valid URL"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        expires_at = None
        if raw_expires_at is not None:
            if not isinstance(raw_expires_at, str):
                return Response(
                    {"error": "expiresAt must be an ISO date string or null"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            expires_at = _parse_iso_datetime(raw_expires_at)
            if expires_at is None:
                return Response(
                    {"error": "expiresAt must be a valid ISO date"},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if expires_at <= timezone.now():
                return Response(
                    {"error": "Expiration date must be in the future"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        url = Url.objects.filter(short_code=short_code, user=request.user).first()
        if not url:
            return Response(
                {"error": "Short URL not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        url.original_url = original_url
        url.expires_at = expires_at
        url.save(update_fields=["original_url", "expires_at"])

        invalidate_cached_url(short_code)

        return Response(UrlSerializer(url).data, status=status.HTTP_200_OK)

    @extend_schema(tags=["URLs"], responses={204: None})
    def delete(self, request, short_code: str):
        deleted_count, _ = Url.objects.filter(
            short_code=short_code, user=request.user
        ).delete()

        if deleted_count == 0:
            return Response(
                {"error": "Short URL not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        invalidate_cached_url(short_code)

        return Response(status=status.HTTP_204_NO_CONTENT)


class UrlAnalyticsView(APIView):
    """Return click statistics, top referrers, and recent clicks for an owned URL."""

    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Analytics"], responses={200: UrlAnalyticsResponseSerializer})
    def get(self, request, short_code: str):
        url = Url.objects.filter(short_code=short_code, user=request.user).first()
        if not url:
            return Response(
                {"error": "Short URL not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        last_clicked_at = url.clicks.aggregate(last=Max("clicked_at"))["last"]
        recent_clicks = url.clicks.order_by("-clicked_at")[:20]

        top_referrers_qs = (
            url.clicks.annotate(
                referrer_label=Coalesce(
                    "referrer", Value("Direct"), output_field=TextField()
                )
            )
            .values("referrer_label")
            .annotate(clicks=Count("id"))
            .order_by("-clicks")[:10]
        )
        top_referrers = [
            {"referrer": item["referrer_label"], "clicks": item["clicks"]}
            for item in top_referrers_qs
        ]

        return Response(
            {
                "shortCode": url.short_code,
                "originalUrl": url.original_url,
                "createdAt": url.created_at,
                "clickCount": url.click_count,
                "lastClickedAt": last_clicked_at,
                "topReferrers": top_referrers,
                "recentClicks": RecentClickSerializer(recent_clicks, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class RedirectShortUrlView(APIView):
    """Resolve a short code (via Redis cache or PostgreSQL), record click, and redirect."""

    @extend_schema(tags=["URLs"], responses={302: None})
    def get(self, request, short_code: str):
        cached = get_cached_url(short_code)
        if cached is not None:
            expires_at = cached.get("expires_at")
            if expires_at is not None and expires_at <= timezone.now():
                return Response(
                    {"error": "Short URL has expired"},
                    status=status.HTTP_410_GONE,
                )

            if _record_click(cached["id"], request):
                return HttpResponseRedirect(cached["original_url"])

            # Cached record no longer exists in DB; invalidate stale cache and continue to DB check.
            invalidate_cached_url(short_code)

        url = Url.objects.filter(short_code=short_code).first()
        if not url:
            return Response(
                {"error": "Short URL not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        if url.is_expired:
            return Response(
                {"error": "Short URL has expired"},
                status=status.HTTP_410_GONE,
            )

        cache_url(url)
        _record_click(url.id, request)

        return HttpResponseRedirect(url.original_url)
