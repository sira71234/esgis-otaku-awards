from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode

from accounts.models import ClubInvite
from accounts.services import SESSION_INVITE_KEY

from .models import Edition


def site_context(request):
    """Edition, countdown and auth mode available to every public template."""
    now = timezone.now()
    try:
        edition = Edition.load()
    except Exception:  # database not migrated yet (e.g. during collectstatic)
        edition = Edition()
    state = edition.state(now)
    target, countdown_kind = edition.target_dt(now)

    pending_invite = False
    try:
        code = request.session.get(SESSION_INVITE_KEY)
        pending_invite = bool(code and ClubInvite.objects.filter(code=code, is_active=True).exists())
    except Exception:
        pending_invite = False

    current_url = request.get_full_path()
    if settings.GOOGLE_ENABLED:
        login_href = "/accounts/google/login/?" + urlencode({"process": "login", "next": current_url})
    elif settings.DEMO_AUTH:
        login_href = reverse("accounts:demo_login") + "?" + urlencode({"next": current_url})
    else:
        login_href = reverse("accounts:voter_login") + "?" + urlencode({"next": current_url})

    return {
        "edition": edition,
        "now": now,
        "vote_state": state.value,
        "vote_state_label": state.label,
        "is_vote_open": state == Edition.State.OPEN,
        "is_vote_upcoming": state == Edition.State.UPCOMING,
        "is_vote_closed": state == Edition.State.CLOSED,
        "results_public": state == Edition.State.CLOSED and edition.results_published,
        "countdown_target": target,
        "countdown_kind": countdown_kind,
        "countdown_target_iso": target.isoformat() if target else "",
        "GOOGLE_ENABLED": settings.GOOGLE_ENABLED,
        "DEMO_AUTH": settings.DEMO_AUTH,
        "login_href": login_href,
        "pending_invite": pending_invite,
    }
