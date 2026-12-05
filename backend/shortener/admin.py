from django.contrib import admin

from .models import Url, UrlClick


@admin.register(Url)
class UrlAdmin(admin.ModelAdmin):
    list_display = ("id", "short_code", "original_url", "user", "click_count", "created_at")
    search_fields = ("short_code", "original_url", "custom_alias")


@admin.register(UrlClick)
class UrlClickAdmin(admin.ModelAdmin):
    list_display = ("id", "url", "clicked_at", "ip_address", "referrer")
    search_fields = ("url__short_code", "ip_address", "referrer")
