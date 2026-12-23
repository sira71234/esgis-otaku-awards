from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.core.paginator import Paginator
from django.db.models import Count, Max, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import ClubInvite, User
from accounts.services import safe_next
from awards.models import Anime, AuditLog, Category, Edition, Nominee, Vote
from awards.services import (
    MAX_NOMINEES,
    MIN_NOMINEES,
    category_score,
    log_action,
    nominee_has_rankings,
    participation_stats,
)

from .forms import (
    AccountProfileForm,
    AdminCreateForm,
    AdminLoginForm,
    AnimeForm,
    CategoryForm,
    NomineeForm,
    ScheduleForm,
)

DEFAULT_ADMIN_EMAIL = "super@otaku.esgis"
DEFAULT_ADMIN_PASSWORD = "Otaku2026!"


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------
def organizer_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(reverse("dashboard:login") + "?" + urlencode({"next": request.get_full_path()}))
        if not request.user.is_admin_role:
            return render(
                request,
                "awards/error_403.html",
                {
                    "error_title": "Espace réservé aux organisateurs",
                    "error_message": "Ton compte votant ne donne pas accès aux coulisses. Retourne à l'espace public pour voter.",
                },
                status=403,
            )
        return view(request, *args, **kwargs)

    return wrapper


def superadmin_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(reverse("dashboard:login") + "?" + urlencode({"next": request.get_full_path()}))
        if not request.user.is_super_admin_role:
            return render(
                request,
                "awards/error_403.html",
                {
                    "error_title": "Réservé au super admin",
                    "error_message": "Cette action est réservée au super admin de l'édition.",
                },
                status=403,
            )
        return view(request, *args, **kwargs)

    return wrapper


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _move_in_order(queryset, pk, direction, order_field="order"):
    items = list(queryset.order_by(order_field, "id"))
    index = next((i for i, obj in enumerate(items) if obj.pk == int(pk)), None)
    if index is None:
        return False
    target = index - 1 if direction == "up" else index + 1
    if target < 0 or target >= len(items):
        return False
    items[index], items[target] = items[target], items[index]
    for position, obj in enumerate(items, start=1):
        if getattr(obj, order_field) != position:
            setattr(obj, order_field, position)
            obj.save(update_fields=[order_field])
    return True


def _normalize_orders(queryset, order_field="order"):
    for position, obj in enumerate(queryset.order_by(order_field, "id"), start=1):
        if getattr(obj, order_field) != position:
            setattr(obj, order_field, position)
            obj.save(update_fields=[order_field])


def _all_categories_with_counts():
    nominee_counts = (
        Nominee.objects.values("category_id").annotate(total=Count("id")).values_list("category_id", "total")
    )
    nominee_map = dict(nominee_counts)
    vote_counts = Vote.objects.values("category_id").annotate(total=Count("id")).values_list("category_id", "total")
    vote_map = dict(vote_counts)
    categories = list(Category.objects.all().order_by("order", "id"))
    for category in categories:
        category.nominee_total = nominee_map.get(category.id, 0)
        category.votes_total = vote_map.get(category.id, 0)
    return categories


# ---------------------------------------------------------------------------
# Organizer login
# ---------------------------------------------------------------------------
def admin_login(request):
    next_url = safe_next(request, reverse("dashboard:overview"))
    if request.user.is_authenticated and request.user.is_admin_role:
        return redirect(next_url)

    form = AdminLoginForm(request=request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        log_action(user, "Connexion aux coulisses", user.display_name)
        messages.success(request, f"Bienvenue dans les coulisses, {user.short_name}.")
        return redirect(next_url)

    return render(
        request,
        "dashboard/login.html",
        {
            "form": form,
            "next": next_url,
            "demo_email": DEFAULT_ADMIN_EMAIL,
            "demo_password": DEFAULT_ADMIN_PASSWORD,
            "show_demo_hint": settings.DEMO_AUTH,
        },
    )


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------
@organizer_required
def overview(request):
    now = timezone.now()
    edition = Edition.load()
    state = edition.state(now)
    user = request.user
    is_super = user.is_super_admin_role
    stats = participation_stats(now)
    categories = _all_categories_with_counts()

    active_categories = [c for c in categories if c.is_active]
    not_ready = [c for c in active_categories if not (MIN_NOMINEES <= c.nominee_total <= MAX_NOMINEES)]
    ready_active = [c for c in active_categories if MIN_NOMINEES <= c.nominee_total <= MAX_NOMINEES]

    can_see_scores = is_super or state == Edition.State.CLOSED
    live_leaders = []
    if can_see_scores:
        for category in ready_active:
            score = category_score(category)
            live_leaders.append(
                {
                    "category": category,
                    "leader": score["leader"],
                    "has_votes": score["has_votes"],
                    "total_votes": score["total_votes"],
                }
            )

    category_progress = sorted(stats["per_category"], key=lambda item: (-item["votes"], item["category"].order))
    recent_logs = list(AuditLog.objects.select_related("actor")[:6])

    context = {
        "dash_section": "overview",
        "page_title": "Vue d'ensemble",
        "now": now,
        "state": state.value,
        "is_super": is_super,
        "stats": stats,
        "categories": categories,
        "not_ready": not_ready,
        "active_count": len(active_categories),
        "ready_count": len(ready_active),
        "can_see_scores": can_see_scores,
        "live_leaders": live_leaders,
        "live_preview": is_super and state != Edition.State.CLOSED,
        "category_progress": category_progress,
        "recent_logs": recent_logs,
        "spikes": stats["spikes"][:3],
        "published": edition.results_published,
    }
    return render(request, "dashboard/overview.html", context)


# ---------------------------------------------------------------------------
# Categories & nominees
# ---------------------------------------------------------------------------
@organizer_required
def categories_list(request):
    categories = _all_categories_with_counts()
    context = {
        "dash_section": "categories",
        "page_title": "Catégories & nominés",
        "categories": categories,
        "active_count": sum(1 for c in categories if c.is_active),
        "ready_count": sum(1 for c in categories if c.is_active and c.is_ready),
        "total_nominees": sum(c.nominee_total for c in categories),
    }
    return render(request, "dashboard/categories.html", context)


@organizer_required
def category_create(request):
    form = CategoryForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        category = form.save(commit=False)
        category.order = (Category.objects.aggregate(m=Max("order"))["m"] or 0) + 1
        category.save()
        log_action(request.user, "Catégorie créée", category.name)
        messages.success(
            request,
            f"La catégorie « {category.name} » est créée. Ajoute-lui maintenant {MIN_NOMINEES} à {MAX_NOMINEES} nominés.",
        )
        return redirect("dashboard:category_edit", pk=category.pk)
    return render(
        request,
        "dashboard/category_form.html",
        {
            "dash_section": "categories",
            "page_title": "Nouvelle catégorie",
            "form": form,
            "is_create": True,
        },
    )


@organizer_required
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    was_active = category.is_active

    if request.method == "POST":
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            saved = form.save()
            if was_active != saved.is_active:
                if saved.is_active:
                    log_action(request.user, "Catégorie activée", saved.name)
                    messages.success(request, f"« {saved.name} » est maintenant active.")
                else:
                    log_action(request.user, "Catégorie désactivée", saved.name)
                    messages.info(
                        request,
                        f"« {saved.name} » est désactivée : elle n'apparaît plus au vote. Les votes déjà exprimés sont conservés.",
                    )
            else:
                log_action(request.user, "Catégorie modifiée", saved.name)
                messages.success(request, "Catégorie mise à jour.")
            return redirect("dashboard:category_edit", pk=saved.pk)
        messages.error(request, "Corrige les erreurs du formulaire.")
    else:
        form = CategoryForm(instance=category)

    nominees = list(category.nominees.select_related("anime").order_by("order", "id"))
    nominee_form = NomineeForm(category=category)
    context = {
        "dash_section": "categories",
        "page_title": category.name,
        "category": category,
        "form": form,
        "nominees": nominees,
        "nominee_form": nominee_form,
        "nominee_count": len(nominees),
        "is_ready": MIN_NOMINEES <= len(nominees) <= MAX_NOMINEES,
        "can_add_more": len(nominees) < MAX_NOMINEES,
        "min_nominees": MIN_NOMINEES,
        "max_nominees": MAX_NOMINEES,
        "animes_count": Anime.objects.count(),
        "has_votes": category.votes.exists(),
    }
    return render(request, "dashboard/category_edit.html", context)


@organizer_required
@require_POST
def category_move(request, pk, direction):
    if _move_in_order(Category.objects.all(), pk, direction):
        messages.success(request, "Ordre des catégories mis à jour.")
    else:
        messages.info(request, "Cette catégorie ne peut pas être déplacée davantage.")
    return redirect("dashboard:categories")


@organizer_required
@require_POST
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if category.votes.exists():
        messages.error(
            request,
            "Impossible de supprimer cette catégorie : des votes y ont déjà été exprimés. Désactive-la pour la retirer du vote.",
        )
        return redirect("dashboard:category_edit", pk=category.pk)
    name = category.name
    category.delete()
    _normalize_orders(Category.objects.all())
    log_action(request.user, "Catégorie supprimée", name)
    messages.success(request, f"La catégorie « {name} » a été supprimée.")
    return redirect("dashboard:categories")


@organizer_required
@require_POST
def nominee_create(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if category.nominees.count() >= MAX_NOMINEES:
        messages.error(request, f"Cette catégorie compte déjà {MAX_NOMINEES} nominés, le maximum autorisé.")
        return redirect("dashboard:category_edit", pk=category.pk)
    form = NomineeForm(request.POST, request.FILES, category=category)
    if form.is_valid():
        nominee = form.save(commit=False)
        nominee.category = category
        nominee.order = (category.nominees.aggregate(m=Max("order"))["m"] or 0) + 1
        nominee.save()
        log_action(request.user, "Nominé ajouté", f"{nominee.name} — {category.name}")
        messages.success(request, f"« {nominee.name} » a été ajouté à la catégorie.")
    else:
        first_error = next(iter(form.errors.values()))[0] if form.errors else "Formulaire invalide."
        messages.error(request, f"Impossible d'ajouter le nominé : {first_error}")
    return redirect("dashboard:category_edit", pk=category.pk)


@organizer_required
def nominee_edit(request, pk):
    nominee = get_object_or_404(Nominee.objects.select_related("category", "anime"), pk=pk)
    category = nominee.category
    form = NomineeForm(request.POST or None, request.FILES or None, instance=nominee, category=category)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        log_action(request.user, "Nominé modifié", f"{saved.name} — {category.name}")
        messages.success(request, f"« {saved.name} » a été mis à jour.")
        return redirect("dashboard:category_edit", pk=category.pk)
    if request.method == "POST":
        messages.error(request, "Corrige les erreurs du formulaire.")
    return render(
        request,
        "dashboard/nominee_form.html",
        {
            "dash_section": "categories",
            "page_title": f"Modifier {nominee.name}",
            "form": form,
            "nominee": nominee,
            "category": category,
        },
    )


@organizer_required
@require_POST
def nominee_delete(request, pk):
    nominee = get_object_or_404(Nominee.objects.select_related("category"), pk=pk)
    category = nominee.category
    if nominee_has_rankings(nominee):
        messages.error(
            request,
            "Impossible de supprimer ce nominé : des votes ont déjà été exprimés pour lui. Tu peux modifier son nom ou son image.",
        )
        return redirect("dashboard:category_edit", pk=category.pk)
    if category.is_active and category.nominees.count() <= MIN_NOMINEES:
        messages.error(
            request,
            f"Une catégorie active doit compter au moins {MIN_NOMINEES} nominés. Désactive la catégorie pour descendre en dessous.",
        )
        return redirect("dashboard:category_edit", pk=category.pk)
    name = nominee.name
    nominee.delete()
    _normalize_orders(category.nominees.all())
    log_action(request.user, "Nominé supprimé", f"{name} — {category.name}")
    messages.success(request, f"« {name} » a été retiré de la catégorie.")
    return redirect("dashboard:category_edit", pk=category.pk)


@organizer_required
@require_POST
def nominee_move(request, pk, direction):
    nominee = get_object_or_404(Nominee, pk=pk)
    _move_in_order(nominee.category.nominees.all(), pk, direction)
    return redirect("dashboard:category_edit", pk=nominee.category_id)


# ---------------------------------------------------------------------------
# Anime library
# ---------------------------------------------------------------------------
@organizer_required
def animes_list(request):
    query = (request.GET.get("q") or "").strip()
    animes = Anime.objects.annotate(nominees_total=Count("nominees", distinct=True)).order_by("title")
    if query:
        animes = animes.filter(
            Q(title__icontains=query)
            | Q(original_title__icontains=query)
            | Q(studio__icontains=query)
            | Q(genres__icontains=query)
        )
    animes = list(animes)
    for anime in animes:
        anime.nominees_total = getattr(anime, "nominees_total", 0)
    context = {
        "dash_section": "animes",
        "page_title": "Bibliothèque d'animes",
        "animes": animes,
        "query": query,
        "total_animes": Anime.objects.count(),
    }
    return render(request, "dashboard/animes.html", context)


@organizer_required
def anime_create(request):
    form = AnimeForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        anime = form.save()
        log_action(request.user, "Anime ajouté", anime.title)
        messages.success(request, f"« {anime.title} » a été ajouté à la bibliothèque.")
        return redirect("dashboard:animes")
    if request.method == "POST":
        messages.error(request, "Corrige les erreurs du formulaire.")
    return render(
        request,
        "dashboard/anime_form.html",
        {
            "dash_section": "animes",
            "page_title": "Ajouter un anime",
            "form": form,
            "is_create": True,
        },
    )


@organizer_required
def anime_edit(request, pk):
    anime = get_object_or_404(Anime, pk=pk)
    form = AnimeForm(request.POST or None, request.FILES or None, instance=anime)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        log_action(request.user, "Anime modifié", saved.title)
        messages.success(request, f"« {saved.title} » a été mis à jour.")
        return redirect("dashboard:animes")
    if request.method == "POST":
        messages.error(request, "Corrige les erreurs du formulaire.")
    return render(
        request,
        "dashboard/anime_form.html",
        {
            "dash_section": "animes",
            "page_title": f"Modifier {anime.title}",
            "form": form,
            "anime": anime,
            "is_create": False,
        },
    )


@organizer_required
@require_POST
def anime_delete(request, pk):
    anime = get_object_or_404(Anime, pk=pk)
    if anime.nominees.exists():
        messages.error(
            request,
            "Impossible de supprimer cet anime : il est lié à des nominés. Retire d'abord le lien depuis leurs fiches.",
        )
        return redirect("dashboard:animes")
    title = anime.title
    anime.delete()
    log_action(request.user, "Anime supprimé", title)
    messages.success(request, f"« {title} » a été supprimé de la bibliothèque.")
    return redirect("dashboard:animes")


# ---------------------------------------------------------------------------
# Participation & scores
# ---------------------------------------------------------------------------
@organizer_required
def participation(request):
    stats = participation_stats(timezone.now())
    hour_peak = max((item["count"] for item in stats["hour_hist"]), default=0)
    context = {
        "dash_section": "participation",
        "page_title": "Participation & contrôle",
        "stats": stats,
        "hour_peak": hour_peak,
        "spikes": stats["spikes"],
        "per_category_sorted": sorted(
            stats["per_category"], key=lambda item: (-item["votes"], item["category"].order)
        ),
    }
    return render(request, "dashboard/participation.html", context)


@organizer_required
def scores(request):
    now = timezone.now()
    edition = Edition.load()
    state = edition.state(now)
    user = request.user
    is_super = user.is_super_admin_role
    locked = (not is_super) and state != Edition.State.CLOSED

    scores_data = []
    if not locked:
        categories = list(
            Category.objects.visible().prefetch_related("nominees__anime").order_by("order", "id")
        )
        for category in categories:
            scores_data.append(category_score(category))

    context = {
        "dash_section": "scores",
        "page_title": "Scores & classements",
        "state": state.value,
        "state_label": state.label,
        "is_super": is_super,
        "locked": locked,
        "scores": scores_data,
        "live_preview": is_super and state != Edition.State.CLOSED,
        "published": state == Edition.State.CLOSED and edition.results_published,
        "categories": [item["category"] for item in scores_data],
    }
    return render(request, "dashboard/scores.html", context)


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------
ACCOUNT_TABS = [
    ("all", "Tous"),
    ("voters", "Votants"),
    ("internal", "Internes"),
    ("external", "Externes"),
    ("admins", "Organisateurs"),
    ("blocked", "Bloqués"),
]


@organizer_required
def accounts_list(request):
    tab = request.GET.get("tab") or "all"
    if tab not in dict(ACCOUNT_TABS):
        tab = "all"
    query = (request.GET.get("q") or "").strip()

    base = User.objects.all()
    if tab == "voters":
        base = base.filter(role=User.Role.VOTER)
    elif tab == "internal":
        base = base.filter(role=User.Role.VOTER, is_internal=True)
    elif tab == "external":
        base = base.filter(role=User.Role.VOTER, is_internal=False)
    elif tab == "admins":
        base = base.filter(role__in=[User.Role.ADMIN, User.Role.SUPER_ADMIN])
    elif tab == "blocked":
        base = base.filter(is_blocked=True)

    if query:
        base = base.filter(Q(display_name__icontains=query) | Q(email__icontains=query))

    base = base.annotate(votes_count=Count("votes", distinct=True)).order_by("-created_at", "-id")
    paginator = Paginator(base, 18)
    page_obj = paginator.get_page(request.GET.get("page"))
    for obj in page_obj:
        obj.votes_count = getattr(obj, "votes_count", 0)

    counts = {
        "all": User.objects.count(),
        "voters": User.objects.filter(role=User.Role.VOTER).count(),
        "internal": User.objects.filter(role=User.Role.VOTER, is_internal=True).count(),
        "external": User.objects.filter(role=User.Role.VOTER, is_internal=False).count(),
        "admins": User.objects.filter(role__in=[User.Role.ADMIN, User.Role.SUPER_ADMIN]).count(),
        "blocked": User.objects.filter(is_blocked=True).count(),
    }
    params = request.GET.copy()
    params.pop("page", None)
    base_query = params.urlencode()

    context = {
        "dash_section": "accounts",
        "page_title": "Comptes",
        "tabs": ACCOUNT_TABS,
        "tab": tab,
        "counts": counts,
        "query": query,
        "page_obj": page_obj,
        "accounts": page_obj.object_list,
        "base_query": base_query,
        "total_results": paginator.count,
        "is_super": request.user.is_super_admin_role,
    }
    return render(request, "dashboard/accounts.html", context)


@superadmin_required
def account_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    next_url = safe_next(request, reverse("dashboard:accounts"))
    form = AccountProfileForm(request.POST or None, instance=target)
    if request.method == "POST" and form.is_valid():
        old_internal = User.objects.only("is_internal").get(pk=target.pk).is_internal
        saved = form.save()
        details = {}
        if "email" in form.changed_data:
            details["email"] = saved.email
        if "display_name" in form.changed_data:
            details["nom"] = saved.display_name
        if form.is_voter_target and old_internal != saved.is_internal:
            details["profil"] = "interne" if saved.is_internal else "externe"
        log_action(request.user, "Profil corrigé", saved.display_name, details)
        messages.success(
            request,
            f"Le profil de {saved.display_name} a été corrigé."
            + (" Les scores sont recalculés avec son nouveau profil." if "profil" in details else ""),
        )
        return redirect(next_url)
    if request.method == "POST":
        messages.error(request, "Corrige les erreurs du formulaire.")
    return render(
        request,
        "dashboard/account_form.html",
        {
            "dash_section": "accounts",
            "page_title": f"Corriger le profil de {target.display_name}",
            "form": form,
            "target": target,
            "next": next_url,
        },
    )


@superadmin_required
@require_POST
def account_toggle_block(request, pk):
    target = get_object_or_404(User, pk=pk)
    next_url = safe_next(request, reverse("dashboard:accounts"))
    if target.pk == request.user.pk:
        messages.error(request, "Tu ne peux pas bloquer ton propre compte.")
        return redirect(next_url)
    if target.role == User.Role.SUPER_ADMIN:
        messages.error(request, "Un compte super admin ne peut pas être bloqué.")
        return redirect(next_url)
    target.is_blocked = not target.is_blocked
    target.save(update_fields=["is_blocked"])
    action = "Compte bloqué" if target.is_blocked else "Compte débloqué"
    log_action(request.user, action, target.display_name, {"email": target.email})
    if target.is_blocked:
        messages.success(request, f"Le compte de {target.display_name} est bloqué. Ses votes déjà exprimés sont conservés.")
    else:
        messages.success(request, f"Le compte de {target.display_name} est de nouveau actif.")
    return redirect(next_url)


# ---------------------------------------------------------------------------
# Admins (super admin only)
# ---------------------------------------------------------------------------
@superadmin_required
def admins_list_create(request):
    form = AdminCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        admin = form.save()
        log_action(request.user, "Admin créé", admin.display_name, {"email": admin.email})
        messages.success(
            request,
            f"Le compte admin de {admin.display_name} est créé. Il peut se connecter sur la page organisateurs.",
        )
        return redirect("dashboard:admins")
    if request.method == "POST":
        messages.error(request, "Corrige les erreurs du formulaire.")
    admins = list(User.objects.filter(role=User.Role.ADMIN).order_by("created_at"))
    super_admins = list(User.objects.filter(role=User.Role.SUPER_ADMIN).order_by("created_at"))
    context = {
        "dash_section": "admins",
        "page_title": "Administrateurs",
        "form": form,
        "admins": admins,
        "super_admins": super_admins,
    }
    return render(request, "dashboard/admins.html", context)


# ---------------------------------------------------------------------------
# Schedule, publication & club link
# ---------------------------------------------------------------------------
@superadmin_required
def schedule(request):
    now = timezone.now()
    edition = Edition.load()
    state = edition.state(now)
    if request.method == "POST":
        old = {"opens_at": edition.opens_at, "closes_at": edition.closes_at}
        form = ScheduleForm(request.POST, instance=edition)
        if form.is_valid():
            saved = form.save(commit=False)
            saved.updated_by = request.user
            saved.save()
            log_action(
                request.user,
                "Programmation du vote",
                f"{saved.opens_at:%d/%m/%Y %H:%M} → {saved.closes_at:%d/%m/%Y %H:%M}",
                {
                    "ancienne_ouverture": old["opens_at"].isoformat(),
                    "ancienne_cloture": old["closes_at"].isoformat(),
                    "nouvelle_ouverture": saved.opens_at.isoformat(),
                    "nouvelle_cloture": saved.closes_at.isoformat(),
                },
            )
            messages.success(request, "La programmation du vote a été mise à jour. L'ouverture et la clôture sont automatiques.")
            return redirect("dashboard:schedule")
        messages.error(request, "La programmation n'a pas pu être enregistrée.")
    else:
        form = ScheduleForm(instance=edition)

    categories = _all_categories_with_counts()
    active = [c for c in categories if c.is_active]
    not_ready = [c for c in active if not (MIN_NOMINEES <= c.nominee_total <= MAX_NOMINEES)]
    invite = ClubInvite.active()
    invite_url = (
        request.build_absolute_uri(reverse("accounts:club_invite", kwargs={"code": invite.code})) if invite else ""
    )
    context = {
        "dash_section": "schedule",
        "page_title": "Horaires & publication",
        "form": form,
        "state": state.value,
        "state_label": state.label,
        "now": now,
        "invite": invite,
        "invite_url": invite_url,
        "active_count": len(active),
        "not_ready": not_ready,
        "can_publish": state == Edition.State.CLOSED,
        "published": edition.results_published,
        "categories_count": len(categories),
        "voters_count": User.objects.filter(role=User.Role.VOTER).count(),
    }
    return render(request, "dashboard/schedule.html", context)


@superadmin_required
@require_POST
def results_publish(request):
    edition = Edition.load()
    now = timezone.now()
    if edition.state(now) != Edition.State.CLOSED:
        messages.error(request, "Le palmarès ne peut être publié qu'après la clôture du vote.")
        return redirect("dashboard:schedule")
    if edition.results_published:
        messages.info(request, "Le palmarès est déjà publié.")
        return redirect("dashboard:schedule")
    edition.results_published = True
    edition.results_published_at = now
    edition.save(update_fields=["results_published", "results_published_at", "updated_at"])
    log_action(request.user, "Palmarès publié", edition.title)
    messages.success(request, "Le palmarès est publié ! Les visiteurs peuvent découvrir les résultats.")
    return redirect("dashboard:schedule")


@superadmin_required
@require_POST
def results_unpublish(request):
    edition = Edition.load()
    if not edition.results_published:
        messages.info(request, "Le palmarès n'est pas publié.")
        return redirect("dashboard:schedule")
    edition.results_published = False
    edition.results_published_at = None
    edition.save(update_fields=["results_published", "results_published_at", "updated_at"])
    log_action(request.user, "Palmarès dépublié", edition.title)
    messages.info(request, "Le palmarès est masqué au public. Les scores restent visibles dans les coulisses.")
    return redirect("dashboard:schedule")


@superadmin_required
@require_POST
def club_link_regenerate(request):
    ClubInvite.objects.filter(is_active=True).update(is_active=False)
    invite = ClubInvite.objects.create(label="Lien officiel du club", created_by=request.user)
    log_action(request.user, "Lien club régénéré", invite.label)
    messages.success(
        request,
        "Nouveau lien club généré. L'ancien lien est invalide : pense à partager le nouveau aux membres.",
    )
    return redirect("dashboard:schedule")


# ---------------------------------------------------------------------------
# Audit journal
# ---------------------------------------------------------------------------
@organizer_required
def journal(request):
    logs = AuditLog.objects.select_related("actor").order_by("-created_at", "-id")
    paginator = Paginator(logs, 30)
    page_obj = paginator.get_page(request.GET.get("page"))
    context = {
        "dash_section": "journal",
        "page_title": "Journal d'activité",
        "page_obj": page_obj,
        "logs": page_obj.object_list,
        "total_results": paginator.count,
    }
    return render(request, "dashboard/journal.html", context)
