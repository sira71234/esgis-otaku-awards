from django.contrib import messages
from django.contrib.auth import logout


class BlockedUserMiddleware:
    """Kick blocked accounts out immediately, even with an existing session."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and getattr(user, "is_blocked", False):
            logout(request)
            messages.error(
                request,
                "Ton compte a été bloqué. Contacte un organisateur du club pour en savoir plus.",
                extra_tags="blocked",
            )
        return self.get_response(request)
