from hashlib import sha256

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.urls import reverse


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not settings.DEBUG:
            response["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "img-src 'self' data: https://cdn.jsdelivr.net; "
                "font-src 'self' data:; object-src 'none'; frame-ancestors 'none'; "
                "base-uri 'self'; form-action 'self'"
            )
        return response


class LoginRateLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST" and request.path in {reverse("login"), reverse("admin:login")}:
            address = request.META.get("REMOTE_ADDR", "")
            key = "login:" + sha256(address.encode()).hexdigest()
            cache.add(key, 0, settings.LOGIN_RATE_WINDOW)
            try:
                attempts = cache.incr(key)
            except ValueError:
                cache.add(key, 1, settings.LOGIN_RATE_WINDOW)
                attempts = 1
            if attempts > settings.LOGIN_RATE_LIMIT:
                return HttpResponse("Muitas tentativas. Tente novamente mais tarde.", status=429,
                                    headers={"Retry-After": str(settings.LOGIN_RATE_WINDOW)})
        return self.get_response(request)
