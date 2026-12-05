import bcrypt
from django.test import TestCase
from rest_framework.test import APIClient

from .models import User


class AuthEndpointsTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.email = "interview@example.com"
        self.password = "StrongPassword123!"
        self.user = User.objects.create_user(email=self.email, password=self.password)

    def test_register_success(self):
        response = self.client.post(
            "/auth/register",
            {"email": "  NewUser@Example.com  ", "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["email"], "newuser@example.com")
        self.assertIn("id", data)
        self.assertIn("createdAt", data)

    def test_register_validation_and_duplicate(self):
        duplicate = self.client.post(
            "/auth/register",
            {"email": self.email, "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(duplicate.json(), {"error": "Email is already registered"})

        short_pw = self.client.post(
            "/auth/register",
            {"email": "valid@example.com", "password": "short"},
            format="json",
        )
        self.assertEqual(short_pw.status_code, 400)
        self.assertEqual(
            short_pw.json(), {"error": "Password must be at least 8 characters"}
        )

        bad_email = self.client.post(
            "/auth/register",
            {"email": "not-an-email", "password": "StrongPassword123!"},
            format="json",
        )
        self.assertEqual(bad_email.status_code, 400)
        self.assertEqual(bad_email.json(), {"error": "Email must be valid"})

    def test_login_success(self):
        response = self.client.post(
            "/auth/login",
            {"email": self.email, "password": self.password},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsInstance(data["accessToken"], str)
        self.assertEqual(data["user"]["id"], self.user.id)
        self.assertEqual(data["user"]["email"], self.email)

    def test_login_supports_legacy_nodejs_bcrypt_hashes(self):
        legacy_password = "LegacyPassword123!"
        legacy_hash = bcrypt.hashpw(
            legacy_password.encode("utf-8"), bcrypt.gensalt(rounds=4)
        ).decode("utf-8")
        User.objects.create(email="legacy@example.com", password=legacy_hash)

        response = self.client.post(
            "/auth/login",
            {"email": "legacy@example.com", "password": legacy_password},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("accessToken", response.json())

    def test_login_rejects_wrong_password_and_missing_credentials(self):
        wrong = self.client.post(
            "/auth/login",
            {"email": self.email, "password": "WrongPassword123!"},
            format="json",
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.json(), {"error": "Invalid email or password"})

        missing = self.client.post("/auth/login", {}, format="json")
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(missing.json(), {"error": "email must be a string"})

    def test_me_endpoint_requires_auth_and_returns_user(self):
        unauth = self.client.get("/auth/me")
        self.assertEqual(unauth.status_code, 401)
        self.assertEqual(unauth.json(), {"error": "Authentication required"})

        login = self.client.post(
            "/auth/login",
            {"email": self.email, "password": self.password},
            format="json",
        )
        token = login.json()["accessToken"]

        me = self.client.get("/auth/me", HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(me.status_code, 200)
        body = me.json()
        self.assertEqual(body["id"], self.user.id)
        self.assertEqual(body["email"], self.email)
        self.assertEqual(
            body["user"], {"userId": str(self.user.id), "email": self.email}
        )
