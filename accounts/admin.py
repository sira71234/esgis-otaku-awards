from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class OtakuUserAdmin(BaseUserAdmin):
    list_display = (
        "display_name",
        "email",
        "role",
        "is_internal",
        "is_blocked",
        "is_active",
        "created_at",
        "last_login",
    )
    list_filter = ("role", "is_internal", "is_blocked", "is_active")
    search_fields = ("display_name", "email")
    ordering = ("-created_at",)
    readonly_fields = ("last_login", "date_joined", "created_at")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profil", {"fields": ("display_name", "avatar_url", "is_internal")}),
        ("Rôle & accès", {"fields": ("role", "is_active", "is_blocked")}),
        ("Repères", {"fields": ("last_login", "date_joined", "created_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "display_name", "role", "password1", "password2"),
            },
        ),
    )

    def has_add_permission(self, request):
        # Admin accounts are created from the super admin dashboard.
        return False

    def has_delete_permission(self, request, obj=None):
        return False
