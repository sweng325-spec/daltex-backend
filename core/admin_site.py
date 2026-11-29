from django.contrib.admin import AdminSite
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError


class SuperuserAuthenticationForm(AuthenticationForm):
    """Rejects login attempts immediately if the user is not a superuser."""

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not (user.is_active and user.is_superuser):
            raise ValidationError(
                "Access denied: Only active superusers are permitted to log into the admin panel.",
                code="not_superuser",
            )


class SuperuserOnlyAdminSite(AdminSite):
    site_header = "Administration"
    site_title = "Admin Portal"
    index_title = "Welcome to Admin Portal"
    login_form = SuperuserAuthenticationForm  # 🔒 Blocks non-superusers during authentication

    def has_permission(self, request):
        return request.user.is_active and request.user.is_superuser


# Instantiate custom admin site
custom_admin_site = SuperuserOnlyAdminSite(name='custom_admin')