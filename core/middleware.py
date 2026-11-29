
from django.http import HttpResponseForbidden
from django.urls import reverse

class SuperuserAdminMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        admin_url = reverse('admin:index')  # Usually '/admin/'
        
        if request.path.startswith(admin_url):
            if not (request.user.is_authenticated and request.user.is_active and request.user.is_superuser):
                return HttpResponseForbidden("Access Denied: Superuser access required.")
                
        return self.get_response(request)