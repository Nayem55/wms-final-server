from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib import admin

from apps.users.models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ("phone_number",)
    list_display = ("phone_number", "username", "role", "outlet", "zone", "is_staff", "is_active")
    search_fields = ("phone_number", "username", "email", "outlet", "zone")
    list_filter = ("role", "is_staff", "is_active")

    fieldsets = (
        (None, {"fields": ("phone_number", "username", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "email", "avatar")}),
        ("WMS", {"fields": ("role", "outlet", "zone", "group", "asm", "rsm", "som")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined", "deleted_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("phone_number", "username", "password1", "password2", "role"),
            },
        ),
    )
