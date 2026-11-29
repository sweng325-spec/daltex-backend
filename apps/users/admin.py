from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from .models import UserProfile


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = "Profile"
    fk_name = "user"


# Re-register UserAdmin to display UserProfile inline
class UserAdmin(BaseUserAdmin):
    inlines = (UserProfileInline,)
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "get_role",
        "is_staff",
        "is_active",
    )

    @admin.display(description="Role")
    def get_role(self, instance):
        if hasattr(instance, "profile"):
            return instance.profile.role
        return "No Profile"


# Unregister standard User admin and register customized UserAdmin
admin.site.unregister(User)
admin.site.register(User, UserAdmin)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "role")
    search_fields = ("user__username", "user__email", "role")
    list_filter = ("role",)
    raw_id_fields = ("user",)