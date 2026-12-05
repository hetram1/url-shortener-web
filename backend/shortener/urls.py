from django.urls import path

from .views import UrlAnalyticsView, UrlDetailView, UrlListCreateView

urlpatterns = [
    path("urls", UrlListCreateView.as_view(), name="url-list-create"),
    path(
        "urls/<str:short_code>/analytics",
        UrlAnalyticsView.as_view(),
        name="url-analytics",
    ),
    path("urls/<str:short_code>", UrlDetailView.as_view(), name="url-detail"),
]
