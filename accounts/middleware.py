import hashlib
import logging
from urllib.parse import parse_qs, urlparse

from django.contrib import messages
from django.contrib.auth import logout

logger = logging.getLogger(__name__)


def session_fingerprint(request):
    """Empreinte non réversible pour corréler les logs sans exposer le cookie."""
    key = getattr(getattr(request, "session", None), "session_key", None)
    if not key:
        return "none"
    return hashlib.sha256(key.encode()).hexdigest()[:8]


class AuthFlowMiddleware:
    """Empêche la mise en cache des étapes OAuth et trace les départs Google."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/accounts/") or request.path.startswith("/connexion/"):
            response.setdefault("Cache-Control", "no-store")
        location = response.get("Location", "")
        if request.path.startswith("/accounts/google/login/") and location.startswith(
            "https://accounts.google.com/"
        ):
            state = parse_qs(urlparse(location).query).get("state", [""])[0]
            states = getattr(request, "session", {}).get("socialaccount_states", {})
            logger.info(
                "Connexion Google initiée state=%s state_stored=%s states_count=%s session_hash=%s",
                state,
                state in states,
                len(states),
                session_fingerprint(request),
            )
        return response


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
