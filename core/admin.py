from django.contrib import admin
from django.contrib.auth.models import User
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .admin_site import custom_admin_site  # Import custom site
from .models import UserProfile


class UserProfileInline(admin.StackedInline):
    model = UserProfile
    can_delete = False
    verbose_name_plural = "Profile"
    fk_name = "user"


class CustomUserAdmin(BaseUserAdmin):
    inlines = (UserProfileInline,)
    list_display = ("username", "email", "first_name", "last_name", "get_role", "is_superuser", "is_active")

    @admin.display(description="Role")
    def get_role(self, instance):
        if hasattr(instance, "profile"):
            return instance.profile.role
        return "No Profile"


# Register with custom_admin_site
custom_admin_site.register(User, CustomUserAdmin)
custom_admin_site.register(UserProfile)