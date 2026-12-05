import redis as redis_lib
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from .cache import reset_redis_client
from .models import Url


def _test_redis_url() -> str:
    base = settings.REDIS_URL.rstrip("/")
    if base.rsplit("/", 1)[-1].isdigit():
        base = base.rsplit("/", 1)[0]
    return f"{base}/15"


@override_settings(REDIS_URL=_test_redis_url())
class UrlShortenerApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user_a = User.objects.create_user(
            email="usera@example.com", password="StrongPassword123!"
        )
        self.user_b = User.objects.create_user(
            email="userb@example.com", password="StrongPassword123!"
        )
        self.token_a = self._login("usera@example.com", "StrongPassword123!")
        self.token_b = self._login("userb@example.com", "StrongPassword123!")

        reset_redis_client()
        self._flush_test_redis()

    def tearDown(self):
        self._flush_test_redis()
        reset_redis_client()

    def _flush_test_redis(self):
        try:
            redis_lib.Redis.from_url(
                _test_redis_url(), socket_connect_timeout=1, socket_timeout=1
            ).flushdb()
        except Exception:
            pass

    def _login(self, email: str, password: str) -> str:
        res = self.client.post(
            "/auth/login", {"email": email, "password": password}, format="json"
        )
        self.assertEqual(res.status_code, 200)
        return res.json()["accessToken"]

    def _auth_headers(self, token: str) -> dict:
        return {"HTTP_AUTHORIZATION": f"Bearer {token}"}

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"status": "ok", "service": "url-shortener"}
        )

    def test_docs_and_cors_headers(self):
        schema_res = self.client.get("/api/schema")
        self.assertEqual(schema_res.status_code, 200)

        docs_res = self.client.get("/docs")
        self.assertEqual(docs_res.status_code, 200)

        cors_res = self.client.get(
            "/health", HTTP_ORIGIN="http://localhost:5173"
        )
        self.assertEqual(cors_res.status_code, 200)
        self.assertEqual(
            cors_res["Access-Control-Allow-Origin"], "http://localhost:5173"
        )

    def test_protected_endpoints_require_authentication(self):
        res_create = self.client.post(
            "/urls", {"originalUrl": "https://example.com"}, format="json"
        )
        self.assertEqual(res_create.status_code, 401)
        self.assertEqual(res_create.json(), {"error": "Authentication required"})

        res_list = self.client.get("/urls")
        self.assertEqual(res_list.status_code, 401)
        self.assertEqual(res_list.json(), {"error": "Authentication required"})

        res_update = self.client.put(
            "/urls/test123", {"originalUrl": "https://example.com"}, format="json"
        )
        self.assertEqual(res_update.status_code, 401)

        res_delete = self.client.delete("/urls/test123")
        self.assertEqual(res_delete.status_code, 401)

        res_analytics = self.client.get("/urls/test123/analytics")
        self.assertEqual(res_analytics.status_code, 401)

    def test_url_validation(self):
        headers = self._auth_headers(self.token_a)

        invalid_url = self.client.post(
            "/urls", {"originalUrl": "not-a-url"}, format="json", **headers
        )
        self.assertEqual(invalid_url.status_code, 400)
        self.assertEqual(invalid_url.json()["error"], "Invalid request body")

        invalid_alias = self.client.post(
            "/urls",
            {"originalUrl": "https://example.com", "customAlias": "bad@alias"},
            format="json",
            **headers,
        )
        self.assertEqual(invalid_alias.status_code, 400)
        self.assertEqual(invalid_alias.json()["error"], "Invalid request body")

        missing_url = self.client.post("/urls", {}, format="json", **headers)
        self.assertEqual(missing_url.status_code, 400)
        self.assertEqual(missing_url.json()["error"], "Invalid request body")

        past_expiry = self.client.post(
            "/urls",
            {
                "originalUrl": "https://example.com",
                "expiresAt": "2020-01-01T00:00:00.000Z",
            },
            format="json",
            **headers,
        )
        self.assertEqual(past_expiry.status_code, 400)
        self.assertEqual(
            past_expiry.json()["error"], "Expiration date must be in the future"
        )

        first = self.client.post(
            "/urls",
            {"originalUrl": "https://example.com/1", "customAlias": "my-long-custom-alias-over-20-chars"},
            format="json",
            **headers,
        )
        self.assertEqual(first.status_code, 201)

        duplicate = self.client.post(
            "/urls",
            {"originalUrl": "https://example.com/2", "customAlias": "my-long-custom-alias-over-20-chars"},
            format="json",
            **headers,
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(
            duplicate.json(), {"error": "Custom alias is already in use"}
        )

    def test_full_url_lifecycle_and_analytics(self):
        reset_redis_client()
        headers_a = self._auth_headers(self.token_a)
        headers_b = self._auth_headers(self.token_b)

        created = self.client.post(
            "/urls",
            {"originalUrl": "https://example.com/lifecycle"},
            format="json",
            **headers_a,
        )
        self.assertEqual(created.status_code, 201)
        short_code = created.json()["shortCode"]

        # First redirect populates cache and records click 1
        redir1 = self.client.get(
            f"/{short_code}",
            HTTP_USER_AGENT="Lifecycle-Test",
            HTTP_REFERER="https://google.com",
        )
        self.assertEqual(redir1.status_code, 302)
        self.assertEqual(redir1["Location"], "https://example.com/lifecycle")

        # Second redirect hits Redis cache and records click 2
        redir2 = self.client.get(f"/{short_code}")
        self.assertEqual(redir2.status_code, 302)
        self.assertEqual(redir2["Location"], "https://example.com/lifecycle")

        analytics = self.client.get(
            f"/urls/{short_code}/analytics", **headers_a
        )
        self.assertEqual(analytics.status_code, 200)
        body = analytics.json()
        self.assertEqual(body["clickCount"], 2)
        self.assertIsNotNone(body["lastClickedAt"])
        self.assertEqual(len(body["recentClicks"]), 2)
        self.assertIn("clicked_at", body["recentClicks"][0])
        self.assertIn("referrer", body["recentClicks"][0])
        self.assertIn("ip_address", body["recentClicks"][0])
        self.assertTrue(
            any(item["referrer"] == "https://google.com" for item in body["topReferrers"])
        )

        # Ownership enforcement
        list_b = self.client.get("/urls", **headers_b)
        self.assertEqual(list_b.status_code, 200)
        self.assertFalse(
            any(u["shortCode"] == short_code for u in list_b.json()["urls"])
        )
        self.assertEqual(
            self.client.get(f"/urls/{short_code}/analytics", **headers_b).status_code,
            404,
        )
        self.assertEqual(
            self.client.put(
                f"/urls/{short_code}",
                {"originalUrl": "https://example.com/hijack"},
                format="json",
                **headers_b,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(f"/urls/{short_code}", **headers_b).status_code,
            404,
        )

        # Update invalidates cache and redirects to updated URL
        updated = self.client.put(
            f"/urls/{short_code}",
            {"originalUrl": "https://example.com/updated"},
            format="json",
            **headers_a,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["originalUrl"], "https://example.com/updated")

        redir3 = self.client.get(f"/{short_code}")
        self.assertEqual(redir3.status_code, 302)
        self.assertEqual(redir3["Location"], "https://example.com/updated")

        # Delete removes URL and invalidates cache
        deleted = self.client.delete(f"/urls/{short_code}", **headers_a)
        self.assertEqual(deleted.status_code, 204)

        after_delete = self.client.get(f"/{short_code}")
        self.assertEqual(after_delete.status_code, 404)
        self.assertEqual(after_delete.json(), {"error": "Short URL not found"})

    def test_pagination_and_query_validation(self):
        headers = self._auth_headers(self.token_a)
        for idx in range(7):
            self.client.post(
                "/urls",
                {"originalUrl": f"https://example.com/page-{idx}"},
                format="json",
                **headers,
            )

        page1 = self.client.get("/urls?limit=5&offset=0", **headers)
        self.assertEqual(page1.status_code, 200)
        self.assertEqual(len(page1.json()["urls"]), 5)
        self.assertEqual(
            page1.json()["pagination"], {"limit": 5, "offset": 0, "count": 7}
        )

        page2 = self.client.get("/urls?limit=5&offset=5", **headers)
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.json()["urls"]), 2)

        bad_limit = self.client.get("/urls?limit=200", **headers)
        self.assertEqual(bad_limit.status_code, 400)

        bad_offset = self.client.get("/urls?offset=-1", **headers)
        self.assertEqual(bad_offset.status_code, 400)

    def test_expired_url_returns_410(self):
        Url.objects.create(
            short_code="exp123",
            original_url="https://example.com/expired",
            expires_at=timezone.now() - timedelta(minutes=5),
            user=self.user_a,
        )
        with patch("shortener.views.get_cached_url", return_value=None):
            res = self.client.get("/exp123")
        self.assertEqual(res.status_code, 410)
        self.assertEqual(res.json(), {"error": "Short URL has expired"})

    @override_settings(REDIS_URL="redis://127.0.0.1:6399")
    def test_redirect_and_creation_succeed_when_redis_is_unavailable(self):
        reset_redis_client()
        headers = self._auth_headers(self.token_a)

        created = self.client.post(
            "/urls",
            {"originalUrl": "https://example.com/cache-failure-test"},
            format="json",
            **headers,
        )
        self.assertEqual(created.status_code, 201)
        short_code = created.json()["shortCode"]

        redirected = self.client.get(f"/{short_code}")
        self.assertEqual(redirected.status_code, 302)
        self.assertEqual(
            redirected["Location"], "https://example.com/cache-failure-test"
        )

    @override_settings(RATE_LIMIT_MAX_REQUESTS=3)
    def test_rate_limiting_enforced_when_threshold_exceeded(self):
        reset_redis_client()
        headers = self._auth_headers(self.token_a)

        for i in range(3):
            res = self.client.post(
                "/urls",
                {"originalUrl": f"https://example.com/rl-{i}"},
                format="json",
                **headers,
            )
            self.assertEqual(res.status_code, 201)
            self.assertEqual(res["X-RateLimit-Limit"], "3")

        blocked = self.client.post(
            "/urls",
            {"originalUrl": "https://example.com/rl-blocked"},
            format="json",
            **headers,
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.json()["error"], "Too many URL creation requests")
        self.assertIn("Retry-After", blocked)

    def test_error_handling_for_invalid_json_and_unknown_route(self):
        unknown = self.client.get(
            "/__test__/unexpected-error", HTTP_ACCEPT="application/json"
        )
        self.assertEqual(unknown.status_code, 404)

        invalid_json = self.client.post(
            "/auth/login",
            data='{"email":',
            content_type="application/json",
        )
        self.assertEqual(invalid_json.status_code, 400)
        self.assertIsInstance(invalid_json.json()["error"], str)
        self.assertNotIn("SyntaxError", str(invalid_json.json()))
