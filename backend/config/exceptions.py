import logging

from django.http import JsonResponse
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated, ParseError
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger(__name__)


def custom_exception_handler(exc, context):
    """Format DRF exceptions consistently as {"error": "..."} JSON responses."""
    response = exception_handler(exc, context)

    if response is None:
        logger.exception("Unhandled application error", exc_info=exc)
        return Response(
            {"error": "Internal server error"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if isinstance(exc, NotAuthenticated):
        return Response(
            {"error": "Authentication required"},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    if isinstance(exc, AuthenticationFailed):
        return Response(
            {"error": str(exc.detail)},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    if isinstance(exc, ParseError):
        return Response(
            {"error": "Invalid JSON request body"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    data = response.data
    if isinstance(data, dict):
        if "error" in data and isinstance(data["error"], str):
            return response
        if "detail" in data:
            response.data = {"error": str(data["detail"])}
            return response

    response.data = {"error": "Invalid request"}
    return response


def json_not_found(request, exception=None):
    """Return JSON instead of Django HTML for unmatched routes."""
    return JsonResponse({"error": "Not found"}, status=404)


def json_server_error(request):
    """Return JSON instead of Django HTML for unexpected server errors."""
    return JsonResponse({"error": "Internal server error"}, status=500)
