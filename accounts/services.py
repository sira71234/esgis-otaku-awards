"""Helpers for Google sign-in, club links and organizer permissions."""
from django.contrib.auth.models import Group, Permission
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from .models import ClubInvite, User

SESSION_INVITE_KEY = "club_invite_code"
SESSION_INVITE_NEXT_KEY = "club_invite_next"

ORGANIZER_GROUP = "Organisateurs"
ORGANIZER_PERMS = {
    "awards": [
        "view_category", "add_category", "change_category", "delete_category",
        "view_nominee", "add_nominee", "change_nominee", "delete_nominee",
        "view_anime", "add_anime", "change_anime", "delete_anime",
        "view_edition", "view_auditlog",
    ],
    "accounts": ["view_user"],
}


def safe_next(request, default):
    candidate = request.POST.get("next") or request.GET.get("next")
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return default


def voter_login_url(next_url=None):
    url = reverse("accounts:voter_login")
    if next_url:
        from urllib.parse import urlencode

        url = f"{url}?{urlencode({'next': next_url})}"
    return url


def apply_club_invite(request, user, code=None):
    """Upgrade an external voter to internal if a valid club link is pending.

    Returns True when the profile was promoted during this call.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if user.role != User.Role.VOTER or user.is_blocked:
        return False
    pending = code or request.session.get(SESSION_INVITE_KEY)
    if not pending:
        return False
    invite = ClubInvite.objects.filter(code=pending, is_active=True).first()
    request.session.pop(SESSION_INVITE_KEY, None)
    request.session.pop(SESSION_INVITE_NEXT_KEY, None)
    if invite is None:
        return False
    if user.is_internal:
        return False
    user.is_internal = True
    user.save(update_fields=["is_internal"])
    return True


def ensure_organizer_group(user):
    """Give an admin the Django-admin permissions matching the admin role."""
    group, _ = Group.objects.get_or_create(name=ORGANIZER_GROUP)
    perms = []
    for app_label, codenames in ORGANIZER_PERMS.items():
        perms.extend(
            Permission.objects.filter(content_type__app_label=app_label, codename__in=codenames)
        )
    if perms:
        group.permissions.add(*perms)
    if user is not None:
        user.groups.add(group)
    return group


def clear_messages(request):
    """Consume pending messages (used before a redirect that must not repeat them)."""
    storage = get_messages(request)
    for _ in storage:
        pass
