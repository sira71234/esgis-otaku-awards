import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import connection
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts.services import voter_login_url

from .models import Category, CategoryGroup, Edition, Vote
from .services import (
    VoteError,
    cast_ranking,
    category_score,
    required_ranking_length,
)


def _categories_with_nominees():
    return list(
        Category.objects.visible()
        .prefetch_related("nominees__anime")
        .order_by("order", "id")
    )


def _user_rankings_map(user):
    if not user.is_authenticated or not user.is_voter:
        return {}
    return {
        vote.category_id: [int(item) for item in (vote.ranking or [])]
        for vote in Vote.objects.filter(voter=user).only("category_id", "ranking")
    }


def _wants_json(request):
    return (
        request.headers.get("x-requested-with") == "XMLHttpRequest"
        or "application/json" in request.headers.get("accept", "")
    )


def _extract_ranking_ids(post):
    """Read a ranking from either JS hidden fields or no-JS rank selects."""
    if "ranking" in post:
        raw = post.getlist("ranking")
        ids = []
        for item in raw:
            try:
                ids.append(int(item))
            except (TypeError, ValueError):
                raise VoteError("invalid_ranking", "Classement invalide.", status=400)
        return ids

    positioned = []
    seen_positions = {}
    for key in post.keys():
        if not key.startswith("rank_"):
            continue
        try:
            nominee_id = int(key[5:])
        except (TypeError, ValueError):
            continue
        raw_position = (post.get(key) or "").strip()
        if not raw_position or raw_position == "0":
            continue
        try:
            position = int(raw_position)
        except (TypeError, ValueError):
            raise VoteError("invalid_ranking", "Les positions du classement doivent être des nombres.", status=400)
        if position < 1:
            raise VoteError("invalid_ranking", "Les positions du classement doivent être des nombres.", status=400)
        if position in seen_positions:
            raise VoteError("invalid_ranking", "Chaque position ne peut être attribuée qu'à un seul nominé.", status=400)
        seen_positions[position] = nominee_id
        positioned.append((position, nominee_id))
    positioned.sort(key=lambda item: item[0])
    return [nominee_id for _position, nominee_id in positioned]


def home(request):
    now = timezone.now()
    edition = Edition.load()
    state = edition.state(now)
    categories = _categories_with_nominees()

    featured = next((c for c in categories if c.slug == "meilleur-anime"), categories[0] if categories else None)
    featured_nominees = list(featured.nominees.all()) if featured else []
    total_nominees = sum(c.nominee_count for c in categories)
    total_votes = Vote.objects.count()
    participants = Vote.objects.values("voter_id").distinct().count()

    winners = []
    if state == Edition.State.CLOSED and edition.results_published:
        for category in categories:
            score = category_score(category)
            if score["winner"]:
                winners.append(score)
        winners.sort(key=lambda item: item["category"].order)

    context = {
        "categories": categories,
        "featured": featured,
        "featured_nominees": featured_nominees,
        "total_nominees": total_nominees,
        "total_votes": total_votes,
        "participants": participants,
        "winners": winners,
        "featured_winners": winners[:3],
    }
    return render(request, "awards/home.html", context)


def categories_list(request):
    categories = _categories_with_nominees()
    rankings_map = _user_rankings_map(request.user)
    for category in categories:
        category.preview_nominees = list(category.nominees.all())[:3]
        category.voted = category.id in rankings_map
        category.ranking_count = len(rankings_map.get(category.id, []))
    group_counts = {}
    for key, _label in CategoryGroup.choices:
        group_counts[key] = sum(1 for c in categories if c.group == key)
    context = {
        "categories": categories,
        "groups": CategoryGroup.choices,
        "group_counts": group_counts,
        "voted_count": sum(1 for c in categories if c.voted),
        "total_categories": len(categories),
        "total_nominees": sum(c.nominee_count for c in categories),
    }
    return render(request, "awards/categories.html", context)


def category_detail(request, slug):
    now = timezone.now()
    edition = Edition.load()
    state = edition.state(now)
    categories = _categories_with_nominees()
    category = next((c for c in categories if c.slug == slug), None)
    if category is None:
        raise Http404("Catégorie introuvable")

    index = categories.index(category)
    user = request.user
    is_voter = user.is_authenticated and user.is_voter
    rankings_map = _user_rankings_map(user)
    for item in categories:
        item.voted = item.id in rankings_map
    nominees = list(category.nominees.all())
    nominee_by_id = {nominee.id: nominee for nominee in nominees}

    user_ranking_ids = [nid for nid in rankings_map.get(category.id, []) if nid in nominee_by_id]
    user_ranking = [nominee_by_id[nid] for nid in user_ranking_ids]
    for position, nominee in enumerate(user_ranking, start=1):
        nominee.user_rank_position = position
    for nominee in nominees:
        if not hasattr(nominee, "user_rank_position"):
            nominee.user_rank_position = 0
    ranking_summary = " · ".join(f"{position}. {nominee.name}" for position, nominee in enumerate(user_ranking[:5], start=1))
    if len(user_ranking) > 5:
        ranking_summary += f" · +{len(user_ranking) - 5}"

    can_vote = bool(is_voter and not user.is_blocked and state == Edition.State.OPEN)
    anonymous_open = state == Edition.State.OPEN and not user.is_authenticated
    admin_viewer = user.is_authenticated and user.is_admin_role
    voted_count = sum(1 for c in categories if c.id in rankings_map) if is_voter else 0
    total_categories = len(categories)
    all_voted = total_categories > 0 and voted_count == total_categories
    progress_percent = (voted_count / total_categories * 100.0) if total_categories else 0.0

    next_category = None
    if len(categories) > 1:
        if is_voter:
            for offset in range(1, len(categories)):
                candidate = categories[(index + offset) % len(categories)]
                if candidate.id not in rankings_map:
                    next_category = candidate
                    break
        if next_category is None:
            next_category = categories[(index + 1) % len(categories)]
    prev_category = categories[index - 1] if index > 0 else None

    # Once the results are public, show winner badges on the category page.
    show_result_badges = state == Edition.State.CLOSED and edition.results_published
    if show_result_badges:
        score = category_score(category)
        by_id = {row["nominee"].id: row for row in score["rows"]}
        for nominee in nominees:
            row = by_id.get(nominee.id)
            nominee.result_rank = row["rank"] if row and row["has_votes"] else None
            nominee.result_pct = row["final_pct"] if row and row["has_votes"] else None
            nominee.is_winner = bool(row and row["is_winner"])

    context = {
        "category": category,
        "nominees": nominees,
        "categories": categories,
        "category_index": index + 1,
        "can_vote": can_vote,
        "anonymous_open": anonymous_open,
        "admin_viewer": admin_viewer,
        "login_url": voter_login_url(request.get_full_path()),
        "user_ranking": user_ranking,
        "user_ranking_ids": user_ranking_ids,
        "user_ranking_json": json.dumps(user_ranking_ids, separators=(",", ":")),
        "ranking_summary": ranking_summary,
        "rank_positions": range(1, len(nominees) + 1),
        "min_ranked": required_ranking_length(len(nominees)),
        "nominee_count": len(nominees),
        "voted_count": voted_count,
        "total_categories": total_categories,
        "all_voted": all_voted,
        "progress_percent": progress_percent,
        "next_category": next_category,
        "prev_category": prev_category,
        "show_result_badges": show_result_badges,
        "show_results_cta": state == Edition.State.CLOSED and edition.results_published,
        "vote_action": reverse("awards:vote_submit", kwargs={"slug": category.slug}),
    }
    return render(request, "awards/category_detail.html", context)


def _next_ballot_step(user, current_category, categories):
    """Next unvoted category after the current one, otherwise the ballot hub."""
    rankings_map = _user_rankings_map(user)
    if len(categories) > 1 and user.is_voter:
        current_index = next((i for i, c in enumerate(categories) if c.id == current_category.id), 0)
        for offset in range(1, len(categories)):
            candidate = categories[(current_index + offset) % len(categories)]
            if candidate.id not in rankings_map:
                return candidate.get_absolute_url(), f"Catégorie suivante : {candidate.name}"
    all_voted = all(c.id in rankings_map for c in categories)
    if all_voted:
        return reverse("awards:ballot") + "?complete=1", "Voir mon bulletin"
    return reverse("awards:ballot"), "Retour à mon bulletin"


@require_POST
def vote_submit(request, slug):
    wants_json = _wants_json(request)
    now = timezone.now()

    if not request.user.is_authenticated:
        login_url = voter_login_url(reverse("awards:category", kwargs={"slug": slug}))
        if wants_json:
            return JsonResponse(
                {"ok": False, "code": "auth", "message": "Connecte-toi pour voter.", "login_url": login_url},
                status=401,
            )
        return redirect(login_url)

    category = get_object_or_404(Category, slug=slug)

    try:
        ranking_ids = _extract_ranking_ids(request.POST)
        vote, created, changed = cast_ranking(request.user, category, ranking_ids, now=now)
    except VoteError as exc:
        if wants_json:
            payload = {"ok": False, "code": exc.code, "message": exc.message}
            if exc.code == "auth":
                payload["login_url"] = voter_login_url(request.get_full_path())
            return JsonResponse(payload, status=exc.status)
        messages.error(request, exc.message)
        return redirect(category.get_absolute_url())

    categories = _categories_with_nominees()
    rankings_map = _user_rankings_map(request.user)
    voted_count = sum(1 for c in categories if c.id in rankings_map)
    total = len(categories)
    all_voted = total > 0 and voted_count == total
    next_url, next_label = _next_ballot_step(request.user, category, categories)

    if created:
        message = "Ton classement est enregistré."
    elif changed:
        message = "Ton classement a été mis à jour."
    else:
        message = "Ton classement est déjà enregistré."

    if wants_json:
        nominee_by_id = {
            nominee.id: nominee for nominee in category.nominees.select_related("anime")
        }
        ranking_payload = [
            {
                "id": nominee_id,
                "name": nominee_by_id[nominee_id].name,
                "position": position,
                "image_url": nominee_by_id[nominee_id].image_url,
            }
            for position, nominee_id in enumerate(vote.ranking or [], start=1)
            if nominee_id in nominee_by_id
        ]
        return JsonResponse(
            {
                "ok": True,
                "created": created,
                "changed": changed,
                "message": message,
                "ranking": ranking_payload,
                "ranking_names": [item["name"] for item in ranking_payload],
                "top_nominee": ranking_payload[0] if ranking_payload else None,
                "voted_count": voted_count,
                "total_categories": total,
                "all_voted": all_voted,
                "progress_percent": round(voted_count / total * 100.0, 1) if total else 0,
                "next_url": next_url,
                "next_label": next_label,
            }
        )

    messages.success(request, f"{message} Tu peux le modifier jusqu'à la clôture.")
    return redirect(category.get_absolute_url())


@login_required
def ballot(request):
    if not request.user.is_voter:
        messages.info(request, "Les organisateurs ne votent pas. Ton espace est le tableau de bord.")
        return redirect("dashboard:overview" if request.user.is_admin_role else "awards:home")

    now = timezone.now()
    edition = Edition.load()
    state = edition.state(now)
    categories = _categories_with_nominees()
    rankings_map = _user_rankings_map(request.user)
    for category in categories:
        ranking_ids = rankings_map.get(category.id, [])
        by_id = {nominee.id: nominee for nominee in category.nominees.all()}
        category.user_ranking = [by_id[nid] for nid in ranking_ids if nid in by_id]
        category.user_vote = category.user_ranking[0] if category.user_ranking else None
        category.ranking_count = len(category.user_ranking)
        category.voted = bool(category.user_ranking)

    voted_count = sum(1 for c in categories if c.voted)
    total = len(categories)
    all_voted = total > 0 and voted_count == total
    first_unvoted = next((c for c in categories if not c.voted), None)
    if first_unvoted:
        next_url = first_unvoted.get_absolute_url()
        next_label = "Continuer mon bulletin" if voted_count else "Commencer à voter"
    elif categories:
        next_url = categories[0].get_absolute_url()
        next_label = "Revoir mes classements"
    else:
        next_url = reverse("awards:categories")
        next_label = "Découvrir les catégories"

    hour = timezone.localtime(now).hour
    greeting = "Bonsoir" if hour >= 18 or hour < 5 else "Bonjour"

    context = {
        "categories": categories,
        "voted_count": voted_count,
        "total_categories": total,
        "all_voted": all_voted,
        "progress_percent": (voted_count / total * 100.0) if total else 0.0,
        "next_url": next_url,
        "next_label": next_label,
        "greeting": greeting,
        "can_vote_now": state == Edition.State.OPEN,
        "just_completed": request.GET.get("complete") == "1" and all_voted,
    }
    return render(request, "awards/ballot.html", context)


def results(request):
    now = timezone.now()
    edition = Edition.load()
    state = edition.state(now)
    published = state == Edition.State.CLOSED and edition.results_published

    context = {
        "published": published,
        "categories_results": [],
        "winner_count": 0,
    }
    if published:
        categories = _categories_with_nominees()
        for category in categories:
            score = category_score(category)
            public_rows = [
                {
                    "nominee": row["nominee"],
                    "rank": row["rank"],
                    "final_pct": row["final_pct"],
                    "is_winner": row["is_winner"],
                    "is_tie": row["is_tie"],
                    "has_votes": row["has_votes"],
                }
                for row in score["rows"]
            ]
            winner = public_rows[0] if public_rows and score["has_votes"] else None
            others = [
                row for row in public_rows if not (row["is_winner"] and not row.get("is_tie"))
            ]
            context["categories_results"].append(
                {
                    "category": category,
                    "rows": public_rows,
                    "others": others,
                    "winner": winner,
                    "has_votes": score["has_votes"],
                    "total_votes": score["total_votes"],
                }
            )
        context["winner_count"] = len(context["categories_results"])
    return render(request, "awards/results.html", context)


def rules(request):
    return render(request, "awards/rules.html")


# ----- Error handlers -------------------------------------------------------
def error_403(request, exception=None):
    return render(request, "awards/error_403.html", {"error_message": None}, status=403)


def error_404(request, exception=None):
    return render(request, "awards/error_404.html", status=404)


def error_500(request):
    return render(request, "awards/error_500.html", status=500)


# ----- Health check ---------------------------------------------------------
@require_GET
def healthz(request):
    """Lightweight liveness/readiness probe for load balancers and containers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # pragma: no cover - defensive, depends on the live database
        return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
    return JsonResponse({"status": "ok", "database": "ok", "service": "anime-awards-2026"})
