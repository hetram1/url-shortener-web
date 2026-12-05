from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from shortener.views import HealthCheckView, RedirectShortUrlView

urlpatterns = [
    path("health", HealthCheckView.as_view(), name="health"),
    path("api/schema", SpectacularAPIView.as_view(), name="schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("auth/", include("accounts.urls")),
    path("", include("shortener.urls")),
    # Keep the catch-all redirect route last so specific API routes match first.
    path("<str:short_code>", RedirectShortUrlView.as_view(), name="redirect-short-url"),
]

handler404 = "config.exceptions.json_not_found"
handler500 = "config.exceptions.json_server_error"
