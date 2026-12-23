from allauth.socialaccount.adapter import DefaultSocialAccountAdapter

from .models import User


class OtakuSocialAccountAdapter(DefaultSocialAccountAdapter):
    """Populate our custom user model from Google profile data."""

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
