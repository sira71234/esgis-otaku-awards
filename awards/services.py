"""Business rules for the Anime Awards: ranking votes, 65/35 scores, participation."""
from __future__ import annotations

import math
from collections import defaultdict
from functools import cmp_to_key
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import User

from .models import AuditLog, Category, Edition, Vote

INTERNAL_WEIGHT = 0.65
EXTERNAL_WEIGHT = 0.35
MIN_RANKED = 5
MIN_NOMINEES = 4
MAX_NOMINEES = 15
SPIKE_MIN_VOTES = 8


class VoteError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def log_action(actor, action, target_label="", details=None):
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        action=action,
        target_label=target_label or "",
        details=details or {},
    )


def required_ranking_length(nominee_count):
    """Minimum number of nominees to rank: top 5, or every nominee under 5."""
    return min(MIN_RANKED, nominee_count)


def cast_ranking(voter, category, nominee_ids, now=None):
    """Create or replace a voter's ordered ranking for a category.

    Rules (V1.1):
    * the ranking is an ordered list of distinct nominee ids from the category;
    * at least min(5, nominee_count) nominees must be ranked, up to all of them;
    * one ranking per account and per category, editable only while the vote is open.
    Returns (vote, created, changed). Raises VoteError when refused.
    """
    if voter is None or not getattr(voter, "is_authenticated", False):
        raise VoteError("auth", "Connecte-toi pour voter.", status=401)
    if not voter.is_voter or voter.is_blocked or not voter.is_active:
        raise VoteError("forbidden", "Seuls les votants peuvent voter.", status=403)

    if not category.is_active:
        raise VoteError("category_unavailable", "Cette catégorie n'est pas ouverte au vote.", status=409)

    nominee_count = category.nominees.count()
    if not (MIN_NOMINEES <= nominee_count <= MAX_NOMINEES):
        raise VoteError("category_unavailable", "Cette catégorie n'est pas encore prête.", status=409)

    if nominee_ids is None:
        ranking = []
    elif isinstance(nominee_ids, (list, tuple)):
        ranking = list(nominee_ids)
    else:
        raise VoteError("invalid_ranking", "Classement invalide.", status=400)

    cleaned = []
    for item in ranking:
        if isinstance(item, bool):
            raise VoteError("invalid_ranking", "Classement invalide.", status=400)
        try:
            cleaned.append(int(item))
        except (TypeError, ValueError):
            raise VoteError("invalid_ranking", "Classement invalide.", status=400)
    ranking = cleaned

    now = now or timezone.now()
    with transaction.atomic():
        edition = Edition.objects.select_for_update().get(pk=1)
        state = edition.state(now)
        if state == Edition.State.UPCOMING:
            raise VoteError(
                "not_open",
                "Le vote n'est pas encore ouvert. Reviens à l'ouverture !",
                status=409,
            )
        if state == Edition.State.CLOSED:
            raise VoteError(
                "closed",
                "Le vote est clôturé. Il n'est plus possible de voter.",
                status=409,
            )

        required = required_ranking_length(nominee_count)
        if len(ranking) < required:
            if required == nominee_count:
                message = f"Classe tous les {required} nominés de cette catégorie pour valider ton classement."
            else:
                message = f"Classe au moins {required} nominés pour valider ton classement."
            raise VoteError("ranking_too_short", message, status=400)
        if len(ranking) > nominee_count:
            raise VoteError("invalid_ranking", "Ton classement contient trop de nominés.", status=400)
        if len(set(ranking)) != len(ranking):
            raise VoteError("invalid_ranking", "Un nominé ne peut figurer qu'une fois dans ton classement.", status=400)

        valid_ids = set(category.nominees.values_list("id", flat=True))
        if any(nominee_id not in valid_ids for nominee_id in ranking):
            raise VoteError("invalid_ranking", "Un nominé du classement n'appartient pas à cette catégorie.", status=400)

        vote = Vote.objects.select_for_update().filter(voter=voter, category=category).first()
        if vote is None:
            try:
                with transaction.atomic():
                    vote = Vote.objects.create(voter=voter, category=category, ranking=ranking)
                return vote, True, True
            except IntegrityError:
                # Extremely rare double-submit race: fall through to update.
                vote = Vote.objects.select_for_update().get(voter=voter, category=category)
        if list(vote.ranking or []) == ranking:
            return vote, False, False
        vote.ranking = ranking
        vote.save(update_fields=["ranking", "updated_at"])
        return vote, False, True


def nominee_has_rankings(nominee):
    """True when at least one voter ranked this nominee in its category."""
    rankings = Vote.objects.filter(category_id=nominee.category_id).values_list("ranking", flat=True)
    return any(nominee.pk in (ranking or []) for ranking in rankings)


# ---------------------------------------------------------------------------
# Scoring — rank points, 65 % internal percentage + 35 % external percentage
# ---------------------------------------------------------------------------
def _close(x, y):
    return math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-9)


def _compare_rows(a, b):
    """Sort by final score, then internal %, external %, then name.

    Comparing final scores with a tolerance keeps mathematically equal scores
    together so the documented tie-breakers apply instead of floating noise.
    """
    if not _close(a["final_pct"], b["final_pct"]):
        return -1 if a["final_pct"] > b["final_pct"] else 1
    a_internal = a["internal_pct"] if a["internal_pct"] is not None else -1.0
    b_internal = b["internal_pct"] if b["internal_pct"] is not None else -1.0
    if not _close(a_internal, b_internal):
        return -1 if a_internal > b_internal else 1
    a_external = a["external_pct"] if a["external_pct"] is not None else -1.0
    b_external = b["external_pct"] if b["external_pct"] is not None else -1.0
    if not _close(a_external, b_external):
        return -1 if a_external > b_external else 1
    a_name = a["nominee"].name.lower()
    b_name = b["nominee"].name.lower()
    if a_name < b_name:
        return -1
    if a_name > b_name:
        return 1
    return 0


def _same_rank(a, b):
    return (
        _close(a["final_pct"], b["final_pct"])
        and _close(a["internal_pct"] or -1.0, b["internal_pct"] or -1.0)
        and _close(a["external_pct"] or -1.0, b["external_pct"] or -1.0)
    )


def category_score(category):
    """Compute internal %, external %, final weighted score and ranking (V1.1).

    Rules:
    * N = number of nominees in the category;
    * rank 1 earns N points, rank 2 earns N-1, ..., unranked earns 0;
    * group score (%) = points earned / (N × group voters in the category) × 100;
    * final = 0.65 × internal_pct + 0.35 × external_pct when both groups voted;
    * if only one group voted, its percentage is used (weights are renormalised);
    * if nobody voted, every score is 0 and there is no winner;
    * ties are broken by internal %, then external %, then name; exact ties share a rank.
    """
    nominees = list(category.nominees.select_related("anime"))
    nominee_count = len(nominees)
    nominee_by_id = {nominee.id: nominee for nominee in nominees}

    internal_points = defaultdict(int)
    external_points = defaultdict(int)
    internal_voters = 0
    external_voters = 0

    votes = category.votes.select_related("voter").only("id", "voter__is_internal", "ranking")
    for vote in votes:
        if vote.voter.is_internal:
            internal_voters += 1
            target = internal_points
        else:
            external_voters += 1
            target = external_points
        for index, nominee_id in enumerate(vote.ranking or []):
            if index >= nominee_count:
                break
            if nominee_id in nominee_by_id:
                target[nominee_id] += nominee_count - index

    total_voters = internal_voters + external_voters
    internal_denominator = nominee_count * internal_voters
    external_denominator = nominee_count * external_voters

    rows = []
    for nominee in nominees:
        int_points = internal_points[nominee.id]
        ext_points = external_points[nominee.id]
        internal_pct = (int_points / internal_denominator * 100.0) if internal_denominator else None
        external_pct = (ext_points / external_denominator * 100.0) if external_denominator else None
        if total_voters == 0:
            final_pct = 0.0
        elif internal_voters and external_voters:
            final_pct = INTERNAL_WEIGHT * internal_pct + EXTERNAL_WEIGHT * external_pct
        elif internal_voters:
            final_pct = internal_pct
        else:
            final_pct = external_pct
        rows.append(
            {
                "nominee": nominee,
                "internal_points": int_points,
                "external_points": ext_points,
                "internal_pct": internal_pct,
                "external_pct": external_pct,
                "final_pct": final_pct,
                "rank": 1,
                "is_winner": False,
                "is_tie": False,
                "has_votes": total_voters > 0,
            }
        )

    rows.sort(key=cmp_to_key(_compare_rows))
    for index, row in enumerate(rows):
        if index == 0:
            row["rank"] = 1
        elif _same_rank(row, rows[index - 1]):
            row["rank"] = rows[index - 1]["rank"]
        else:
            row["rank"] = index + 1
        row["is_winner"] = total_voters > 0 and row["rank"] == 1
    if total_voters > 0:
        for row in rows:
            row["is_tie"] = row["rank"] == 1 and sum(1 for r in rows if r["rank"] == 1) > 1

    leader = rows[0] if rows and total_voters > 0 else None
    return {
        "category": category,
        "rows": rows,
        "nominee_count": nominee_count,
        "total_votes": total_voters,
        "internal_total": internal_voters,
        "external_total": external_voters,
        "internal_points": sum(internal_points.values()),
        "external_points": sum(external_points.values()),
        "has_votes": total_voters > 0,
        "leader": leader,
        "winner": leader,
    }


def active_ready_categories():
    return (
        Category.objects.visible()
        .prefetch_related("nominees__anime")
        .order_by("order", "id")
    )


# ---------------------------------------------------------------------------
# Participation & control dashboard
# ---------------------------------------------------------------------------
def participation_stats(now=None):
    now = now or timezone.now()
    edition = Edition.load()
    tz = timezone.get_current_timezone()

    voters = User.objects.filter(role=User.Role.VOTER)
    registered_total = voters.count()
    registered_internal = voters.filter(is_internal=True).count()
    registered_external = registered_total - registered_internal

    cast_qs = Vote.objects.all()
    total_votes = cast_qs.count()
    active_ids = set(cast_qs.values_list("voter_id", flat=True).distinct())
    voters_who_voted = voters.filter(pk__in=active_ids).count()
    voted_internal = voters.filter(pk__in=active_ids, is_internal=True).count()
    voted_external = voters_who_voted - voted_internal

    categories = (
        Category.objects.with_counts()
        .filter(is_active=True, nominee_total__gte=MIN_NOMINEES, nominee_total__lte=MAX_NOMINEES)
        .order_by("order", "id")
    )
    per_category = []
    for cat in categories:
        votes = cast_qs.filter(category=cat)
        cat_total = votes.count()
        cat_int = votes.filter(voter__is_internal=True).count()
        cat_ext = cat_total - cat_int
        per_category.append(
            {
                "category": cat,
                "votes": cat_total,
                "internal": cat_int,
                "external": cat_ext,
                "coverage": (cat_total / registered_total * 100.0) if registered_total else 0.0,
            }
        )

    # Votes per day — fill missing days with zero.
    first_day = edition.opens_at.astimezone(tz).date()
    last_day = min(now, edition.closes_at).astimezone(tz).date() if now >= edition.opens_at else first_day
    if last_day < first_day:
        last_day = first_day
    if (last_day - first_day).days > 30:
        first_day = last_day - timedelta(days=30)

    vote_dates = [dt.astimezone(tz).date() for dt in cast_qs.values_list("created_at", flat=True)]
    counts_by_day = defaultdict(int)
    for day in vote_dates:
        counts_by_day[day] += 1
    max_day = max(counts_by_day.values(), default=0)

    daily = []
    day = first_day
    while day <= last_day:
        count = counts_by_day.get(day, 0)
        daily.append(
            {
                "date": day,
                "label": day.strftime("%d/%m"),
                "short_label": f"{day.day} {day.strftime('%b')}".replace(".", ""),
                "count": count,
                "height": round((count / max_day * 100.0) if max_day else 0.0, 2),
            }
        )
        day += timedelta(days=1)
    if not daily:
        daily = [
            {
                "date": first_day,
                "label": first_day.strftime("%d/%m"),
                "short_label": first_day.strftime("%d/%m"),
                "count": 0,
                "height": 0,
            }
        ]

    # Hourly buckets for suspicious spikes.
    hour_counts = defaultdict(int)
    hour_voters = defaultdict(set)
    votes_rows = list(cast_qs.values_list("voter_id", "created_at"))
    for voter_id, dt in votes_rows:
        local = dt.astimezone(tz)
        key = local.replace(minute=0, second=0, microsecond=0)
        hour_counts[key] += 1
        hour_voters[key].add(voter_id)

    spikes = []
    if hour_counts:
        start_hour = min(hour_counts)
        end_hour = max(hour_counts)
        total_hours = int((end_hour - start_hour).total_seconds() // 3600) + 1
        all_hours = [hour_counts.get(start_hour + timedelta(hours=i), 0) for i in range(total_hours)]
        mean = sum(all_hours) / len(all_hours)
        variance = sum((c - mean) ** 2 for c in all_hours) / len(all_hours)
        std = math.sqrt(variance)
        threshold = max(SPIKE_MIN_VOTES, mean + 2 * std, mean * 2.0)
        for key, count in sorted(hour_counts.items(), key=lambda item: -item[1]):
            if count >= threshold:
                end = key + timedelta(hours=1)
                spikes.append(
                    {
                        "start": key,
                        "end": end,
                        "date_label": key.strftime("%d/%m/%Y"),
                        "hour_label": f"{key.strftime('%Hh')}–{end.strftime('%Hh')}",
                        "count": count,
                        "ratio": (count / mean) if mean else 0.0,
                        "share": (count / total_votes * 100.0) if total_votes else 0.0,
                        "distinct_voters": len(hour_voters[key]),
                    }
                )
        spikes.sort(key=lambda item: item["start"], reverse=True)

    # Hourly histogram (24 h) for the control panel.
    hour_hist = []
    hour_by_number = defaultdict(int)
    for key, count in hour_counts.items():
        hour_by_number[key.hour] += count
    max_hour_bucket = max(hour_by_number.values(), default=0)
    for h in range(24):
        c = hour_by_number.get(h, 0)
        hour_hist.append(
            {
                "hour": h,
                "label": f"{h:02d}h",
                "count": c,
                "height": round(c / max_hour_bucket * 100.0, 1) if max_hour_bucket else 0,
            }
        )

    participation_rate = (voters_who_voted / registered_total * 100.0) if registered_total else 0.0
    internal_share = (voted_internal / voters_who_voted * 100.0) if voters_who_voted else 0.0

    return {
        "now": now,
        "edition": edition,
        "registered_total": registered_total,
        "registered_internal": registered_internal,
        "registered_external": registered_external,
        "voters_who_voted": voters_who_voted,
        "voted_internal": voted_internal,
        "voted_external": voted_external,
        "total_votes": total_votes,
        "participation_rate": participation_rate,
        "internal_share": internal_share,
        "per_category": per_category,
        "daily": daily,
        "daily_max": max_day,
        "hour_hist": hour_hist,
        "spikes": spikes,
        "has_votes": total_votes > 0,
    }


def format_percent(value):
    if value is None:
        return "—"
    return f"{value:.1f}".replace(".", ",") + " %"
