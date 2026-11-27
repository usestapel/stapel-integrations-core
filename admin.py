"""Read-only admin without the secrets column."""
from django.contrib import admin

from .models import IntegrationConnection


@admin.register(IntegrationConnection)
class IntegrationConnectionAdmin(admin.ModelAdmin):
    list_display = ("name", "provider", "scope_type", "scope_id", "use_level", "last_check_ok")
    list_filter = ("provider", "scope_type", "last_check_ok")
    search_fields = ("name", "scope_id")
    exclude = ("secrets_encrypted",)

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields if f.name != "secrets_encrypted"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
