from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Case, IntegerField, When
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import ClubInvite, User
from .services import (
    SESSION_INVITE_KEY,
    SESSION_INVITE_NEXT_KEY,
    apply_club_invite,
    safe_next,
    voter_login_url,
)

DEMO_EMAILS = [
    "awa.diop@demo.otaku.esgis",
    "kossi.mensah@demo.otaku.esgis",
    "yasmine.adjo@demo.otaku.esgis",
    "elom.tettey@demo.otaku.esgis",
]


def _pending_invite(request):
    code = request.session.get(SESSION_INVITE_KEY)
    if not code:
        return None
    return ClubInvite.objects.filter(code=code, is_active=True).first()


def voter_login(request):
    next_url = safe_next(request, reverse("awards:ballot"))
    if request.user.is_authenticated:
        if request.user.is_admin_role:
            return redirect("dashboard:overview")
        if request.user.is_voter:
            return redirect(next_url)
    if settings.GOOGLE_ENABLED:
        start_href = "/accounts/google/login/?" + urlencode({"process": "login", "next": next_url})
    elif settings.DEMO_AUTH:
        start_href = reverse("accounts:demo_login") + "?" + urlencode({"next": next_url})
    else:
        start_href = ""
    return render(
        request,
        "accounts/login.html",
        {
            "next": next_url,
            "pending_invite": bool(_pending_invite(request)),
            "start_href": start_href,
        },
    )


def demo_login(request):
    """Local Google-style account chooser used only when Google OAuth is not configured."""
    if not settings.DEMO_AUTH or settings.GOOGLE_ENABLED:
        raise Http404("La connexion de démonstration est désactivée.")

    next_url = safe_next(request, reverse("awards:ballot"))
    pending = _pending_invite(request)
    error = None
    entered_email = ""
    entered_name = ""

    if request.method == "POST":
        entered_email = (request.POST.get("email") or "").strip().lower()
        entered_name = (request.POST.get("display_name") or "").strip()
        try:
            validate_email(entered_email)
        except ValidationError:
            error = "Entre une adresse e-mail valide."
        else:
            user = User.objects.filter(email__iexact=entered_email).first()
            if user is not None:
                if not user.is_voter:
                    error = "Cette adresse appartient à un compte organisateur. Utilise l'espace organisateurs."
                elif user.is_blocked or not user.is_active:
                    error = "Ce compte est bloqué. Contacte un organisateur du club."
            else:
                name = entered_name[:120] or entered_email.split("@")[0].replace(".", " ").title()
                user = User.objects.create_user(
                    email=entered_email,
                    display_name=name,
                    role=User.Role.VOTER,
                    is_internal=False,
                )
            if error is None:
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                messages.success(request, f"Connexion réussie. À toi de jouer, {user.short_name} !")
                return redirect(next_url)

    order = Case(
        *[When(email=email, then=position) for position, email in enumerate(DEMO_EMAILS)],
        default=len(DEMO_EMAILS),
        output_field=IntegerField(),
    )
    demo_accounts = list(
        User.objects.filter(
            role=User.Role.VOTER, is_blocked=False, is_active=True, email__in=DEMO_EMAILS
        ).order_by(order)
    )
    if not demo_accounts:
        demo_accounts = list(
            User.objects.filter(role=User.Role.VOTER, is_blocked=False, is_active=True).order_by("created_at")[:4]
        )

    return render(
        request,
        "accounts/demo_login.html",
        {
            "next": next_url,
            "demo_accounts": demo_accounts,
            "pending_invite": bool(pending),
            "error": error,
            "entered_email": entered_email,
            "entered_name": entered_name,
        },
    )


def club_invite(request, code):
    invite = ClubInvite.objects.filter(code=code, is_active=True).first()
    if invite is None:
        messages.error(request, "Ce lien du club est invalide ou a expiré. Demande le bon lien à un organisateur.")
        return redirect("awards:home")

    next_url = safe_next(request, reverse("awards:ballot"))
    request.session[SESSION_INVITE_KEY] = invite.code
    request.session[SESSION_INVITE_NEXT_KEY] = next_url

    if request.user.is_authenticated:
        if request.user.is_voter:
            promoted = apply_club_invite(request, request.user, code=invite.code)
            if promoted:
                messages.success(
                    request,
                    "Bienvenue au club ! Ton profil de votant·e interne est activé.",
                )
            else:
                messages.info(request, "Tu es déjà votant·e interne. Ton profil est bien à jour.")
            return redirect(next_url)
        messages.info(request, "Le lien du club s'adresse aux votants. Tu es déjà organisateur·rice.")
        return redirect("dashboard:overview")

    messages.info(
        request,
        "Lien du club reconnu ! Connecte-toi avec Google pour activer ton profil de votant·e interne.",
    )
    return redirect(voter_login_url(next_url))


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "Tu es déconnecté·e. À très vite !")
    return redirect("awards:home")
