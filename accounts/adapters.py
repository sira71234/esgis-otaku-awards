import logging

from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.conf import settings

from .middleware import session_fingerprint
from .models import User

logger = logging.getLogger(__name__)


class OtakuSocialAccountAdapter(DefaultSocialAccountAdapter):
    """Populate our custom user model from Google profile data."""

    def on_authentication_error(
        self, request, provider, error=None, exception=None, extra_context=None
    ):
        extra_context = extra_context or {}
        session = getattr(request, "session", None)
        states = session.get("socialaccount_states", {}) if session else {}
        state_param = request.GET.get("state", "")
        cookie_header = request.META.get("HTTP_COOKIE", "")
        cookie_names = sorted(
            {
                part.split("=", 1)[0].strip()
                for part in cookie_header.split(";")
                if "=" in part
            }
        )
        logger.warning(
            "Échec de connexion sociale provider=%s error=%s exception=%r "
            "path=%s query_keys=%s has_code=%s oauth_error=%s "
            "state_param_present=%s state_known=%s stored_state_ids=%s "
            "state_id_in_context=%s session_hash=%s session_cookie_present=%s cookie_names=%s",
            getattr(provider, "id", provider),
            error,
            exception,
            request.path,
            sorted(request.GET.keys()),
            "code" in request.GET,
            request.GET.get("error"),
            bool(state_param),
            bool(state_param and state_param in states),
            sorted(states.keys()),
            extra_context.get("state_id"),
            session_fingerprint(request),
            settings.SESSION_COOKIE_NAME in cookie_names,
            cookie_names,
        )
        return super().on_authentication_error(
            request,
            provider,
            error=error,
            exception=exception,
            extra_context=extra_context,
        )

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        email = (data.get("email") or getattr(user, "email", "") or "").strip().lower()
        user.email = email
        full_name = (
            data.get("name")
            or " ".join(filter(None, [data.get("first_name"), data.get("last_name")])).strip()
            or email.split("@")[0]
        )
        user.display_name = full_name[:120]
        extra_data = getattr(sociallogin.account, "extra_data", {}) or {}
        user.avatar_url = (extra_data.get("picture") or data.get("avatar_url") or "")[:500]
        user.role = User.Role.VOTER
        user.is_internal = False
        return user
