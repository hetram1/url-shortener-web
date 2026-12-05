from django.conf import settings
from django.db import models
from django.utils import timezone


class Url(models.Model):
    """Shortened URL belonging to a user."""

    id = models.BigAutoField(primary_key=True)
    short_code = models.CharField(max_length=50, unique=True)
    original_url = models.TextField()
    custom_alias = models.CharField(max_length=50, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    click_count = models.BigIntegerField(default=0)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="urls",
    )

    class Meta:
        db_table = "urls"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["expires_at"], name="idx_urls_expires_at"),
            models.Index(fields=["user"], name="idx_urls_user_id"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["custom_alias"],
                condition=models.Q(custom_alias__isnull=False),
                name="idx_urls_custom_alias",
            ),
        ]

    @property
    def is_expired(self) -> bool:
        return self.expires_at is not None and self.expires_at <= timezone.now()

    def __str__(self) -> str:
        return f"{self.short_code} -> {self.original_url}"


class UrlClick(models.Model):
    """Individual redirect click event for analytics."""

    id = models.BigAutoField(primary_key=True)
    url = models.ForeignKey(
        Url,
        on_delete=models.CASCADE,
        related_name="clicks",
    )
    clicked_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    referrer = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "url_clicks"
        ordering = ["-clicked_at"]
        indexes = [
            models.Index(fields=["url"], name="idx_url_clicks_url_id"),
            models.Index(fields=["clicked_at"], name="idx_url_clicks_clicked_at"),
        ]

    def __str__(self) -> str:
        return f"Click on {self.url.short_code} at {self.clicked_at}"
