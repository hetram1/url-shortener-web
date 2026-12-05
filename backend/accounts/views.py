from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .authentication import create_access_token
from .models import User
from .serializers import (
    LoginRequestSerializer,
    RegisterRequestSerializer,
    UserSummarySerializer,
)


class RegisterView(APIView):
    """Register a new user with email and password."""

    @extend_schema(
        tags=["Authentication"],
        request=RegisterRequestSerializer,
        responses={201: UserSummarySerializer},
    )
    def post(self, request):
        if not isinstance(request.data, dict):
            return Response(
                {"error": "email must be a string"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = request.data.get("email")
        password = request.data.get("password")

        if not isinstance(email, str):
            return Response(
                {"error": "email must be a string"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not isinstance(password, str):
            return Response(
                {"error": "password must be a string"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        normalized_email = email.strip().lower()
        if not normalized_email:
            return Response(
                {"error": "Email is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            validate_email(normalized_email)
        except DjangoValidationError:
            return Response(
                {"error": "Email must be valid"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if len(password) < 8:
            return Response(
                {"error": "Password must be at least 8 characters"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if User.objects.filter(email=normalized_email).exists():
            return Response(
                {"error": "Email is already registered"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = User.objects.create_user(email=normalized_email, password=password)
        except IntegrityError:
            return Response(
                {"error": "Email is already registered"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            UserSummarySerializer(user).data,
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """Authenticate a user and return a JWT access token."""

    @extend_schema(
        tags=["Authentication"],
        request=LoginRequestSerializer,
        responses={200: UserSummarySerializer},
    )
    def post(self, request):
        if not isinstance(request.data, dict):
            return Response(
                {"error": "email must be a string"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = request.data.get("email")
        password = request.data.get("password")

        if not isinstance(email, str):
            return Response(
                {"error": "email must be a string"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not isinstance(password, str):
            return Response(
                {"error": "password must be a string"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        normalized_email = email.strip().lower()
        if not normalized_email:
            return Response(
                {"error": "Email is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not password:
            return Response(
                {"error": "Password is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = User.objects.filter(email=normalized_email, is_active=True).first()
        if not user or not user.check_password(password):
            return Response(
                {"error": "Invalid email or password"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        access_token = create_access_token(user)

        return Response(
            {
                "accessToken": access_token,
                "user": UserSummarySerializer(user).data,
            },
            status=status.HTTP_200_OK,
        )


class CurrentUserView(APIView):
    """Return the currently authenticated user."""

    permission_classes = [IsAuthenticated]

    @extend_schema(tags=["Authentication"], responses={200: UserSummarySerializer})
    def get(self, request):
        # Include top-level id/email for the React client alongside user for API parity.
        return Response(
            {
                "id": request.user.id,
                "email": request.user.email,
                "user": {
                    "userId": str(request.user.id),
                    "email": request.user.email,
                },
            },
            status=status.HTTP_200_OK,
        )
