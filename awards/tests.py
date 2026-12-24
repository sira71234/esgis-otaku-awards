from datetime import timedelta
from urllib.parse import urlencode

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import AuditLog, Category, Edition, Nominee, Vote
from .services import (
    EXTERNAL_WEIGHT,
    INTERNAL_WEIGHT,
    VoteError,
    cast_ranking,
    category_score,
    nominee_has_rankings,
    participation_stats,
    required_ranking_length,
)


def create_user(email, internal=False, password=None, **extra):
    extra.setdefault("display_name", email.split("@")[0].title())
    return User.objects.create_user(
        email=email,
        password=password,
        is_internal=internal,
        **extra,
    )


def create_category(name="Meilleur Anime", slug="meilleur-anime", nominee_count=4, **extra):
    category = Category.objects.create(name=name, slug=slug, **extra)
    for index in range(1, nominee_count + 1):
        Nominee.objects.create(category=category, name=f"Nominé {name} {index}", order=index)
    return category


def set_edition(opens_delta, closes_delta, published=False):
    now = timezone.now()
    edition, _ = Edition.objects.update_or_create(
        pk=1,
        defaults={
            "opens_at": now + opens_delta,
            "closes_at": now + closes_delta,
            "results_published": published,
            "results_published_at": None,
        },
    )
    return edition


def ranking_ids(category, reverse_order=False):
    ids = list(category.nominees.order_by("order").values_list("id", flat=True))
    return list(reversed(ids)) if reverse_order else ids


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class VoteServiceTests(TestCase):
    def setUp(self):
        self.edition = set_edition(timedelta(days=-1), timedelta(days=1))
        self.category = create_category(nominee_count=6)
        self.nominees = list(self.category.nominees.order_by("order"))
        self.voter = create_user("voter@example.com", internal=False)
        self.internal = create_user("interne@example.com", internal=True)
        self.admin = create_user("admin@example.com", role=User.Role.ADMIN)

    def test_ranking_created_then_changed_without_duplicate(self):
        first = [nominee.id for nominee in self.nominees[:5]]
        vote, created, changed = cast_ranking(self.voter, self.category, first)
        self.assertTrue(created)
        self.assertTrue(changed)
        self.assertEqual(vote.ranking, first)

        reordered = list(reversed(first))
        vote, created, changed = cast_ranking(self.voter, self.category, reordered)
        self.assertFalse(created)
        self.assertTrue(changed)
        self.assertEqual(Vote.objects.filter(voter=self.voter, category=self.category).count(), 1)
        vote.refresh_from_db()
        self.assertEqual(vote.ranking, reordered)
        self.assertEqual(vote.ranked_count, 5)

        vote, created, changed = cast_ranking(self.voter, self.category, reordered)
        self.assertFalse(created)
        self.assertFalse(changed)

    def test_can_rank_all_nominees_beyond_top_five(self):
        all_ids = [nominee.id for nominee in self.nominees]
        vote, created, changed = cast_ranking(self.voter, self.category, all_ids)
        self.assertTrue(created)
        self.assertTrue(changed)
        self.assertEqual(vote.ranking, all_ids)
        self.assertEqual(vote.ranked_count, 6)

    def test_ranking_below_minimum_is_refused(self):
        first = [nominee.id for nominee in self.nominees[:4]]
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, first)
        self.assertEqual(ctx.exception.code, "ranking_too_short")
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("au moins 5", ctx.exception.message)
        self.assertFalse(Vote.objects.exists())

        small = create_category(name="Petite catégorie", slug="petite", nominee_count=4)
        small_ids = ranking_ids(small)
        self.assertEqual(required_ranking_length(4), 4)
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, small, small_ids[:3])
        self.assertEqual(ctx.exception.code, "ranking_too_short")
        self.assertIn("tous les 4", ctx.exception.message)
        vote, created, changed = cast_ranking(self.voter, small, small_ids)
        self.assertTrue(created)
        self.assertEqual(vote.ranking, small_ids)

    def test_duplicate_unknown_and_foreign_nominees_are_refused(self):
        ids = [nominee.id for nominee in self.nominees[:4]]
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ids + [ids[0]])
        self.assertEqual(ctx.exception.code, "invalid_ranking")

        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ids + [999999])
        self.assertEqual(ctx.exception.code, "invalid_ranking")

        other = create_category(name="Autre catégorie", slug="autre", nominee_count=4)
        foreign = other.nominees.first()
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ids + [foreign.id])
        self.assertEqual(ctx.exception.code, "invalid_ranking")

        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ids + ["abc"])
        self.assertEqual(ctx.exception.code, "invalid_ranking")
        self.assertFalse(Vote.objects.filter(voter=self.voter).exists())

    def test_vote_refused_before_opening(self):
        set_edition(timedelta(days=1), timedelta(days=2))
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ranking_ids(self.category))
        self.assertEqual(ctx.exception.code, "not_open")
        self.assertEqual(ctx.exception.status, 409)
        self.assertFalse(Vote.objects.exists())

    def test_vote_refused_after_closing(self):
        set_edition(timedelta(days=-2), timedelta(days=-1))
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ranking_ids(self.category))
        self.assertEqual(ctx.exception.code, "closed")
        self.assertFalse(Vote.objects.exists())

    def test_vote_refused_for_inactive_or_incomplete_category(self):
        self.category.is_active = False
        self.category.save(update_fields=["is_active"])
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ranking_ids(self.category))
        self.assertEqual(ctx.exception.code, "category_unavailable")

        self.category.is_active = True
        self.category.save(update_fields=["is_active"])
        Nominee.objects.filter(pk=self.nominees[5].pk).delete()
        Nominee.objects.filter(pk=self.nominees[4].pk).delete()
        Nominee.objects.filter(pk=self.nominees[3].pk).delete()
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ranking_ids(self.category))
        self.assertEqual(ctx.exception.code, "category_unavailable")

    def test_vote_refused_for_non_voter_blocked_and_anonymous(self):
        ids = ranking_ids(self.category)
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(None, self.category, ids)
        self.assertEqual(ctx.exception.code, "auth")
        self.assertEqual(ctx.exception.status, 401)

        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.admin, self.category, ids)
        self.assertEqual(ctx.exception.code, "forbidden")

        self.voter.is_blocked = True
        self.voter.save(update_fields=["is_blocked"])
        with self.assertRaises(VoteError) as ctx:
            cast_ranking(self.voter, self.category, ids)
        self.assertEqual(ctx.exception.code, "forbidden")

    def test_nominee_has_rankings(self):
        nominee_a, nominee_b, nominee_c = self.nominees[:3]
        cast_ranking(self.voter, self.category, [nominee_a.id, nominee_b.id, nominee_c.id, self.nominees[3].id, self.nominees[4].id])
        self.assertTrue(nominee_has_rankings(nominee_a))
        self.assertTrue(nominee_has_rankings(nominee_c))
        self.assertFalse(nominee_has_rankings(self.nominees[5]))


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class VoteViewTests(TestCase):
    def setUp(self):
        self.edition = set_edition(timedelta(days=-1), timedelta(days=1))
        self.category = create_category(order=1)
        self.category2 = create_category(name="Meilleur Shōnen", slug="meilleur-shonen", order=2)
        self.nominees = list(self.category.nominees.order_by("order"))
        self.nominees2 = list(self.category2.nominees.order_by("order"))
        self.voter = create_user("voter@example.com")
        self.admin = create_user("admin@example.com", role=User.Role.ADMIN)
        self.vote_url = reverse("awards:vote_submit", kwargs={"slug": self.category.slug})
        self.vote_url2 = reverse("awards:vote_submit", kwargs={"slug": self.category2.slug})

    def ajax_post(self, url, ids):
        return self.client.post(
            url,
            {"ranking": ids},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

    def test_anonymous_vote_redirects_to_login_and_returns_to_category(self):
        response = self.client.post(self.vote_url, {"ranking": [nominee.pk for nominee in self.nominees]})
        expected = reverse("accounts:voter_login") + "?" + urlencode(
            {"next": reverse("awards:category", kwargs={"slug": self.category.slug})}
        )
        self.assertRedirects(response, expected, fetch_redirect_response=False)
        self.assertFalse(Vote.objects.exists())

        response = self.ajax_post(self.vote_url, [nominee.pk for nominee in self.nominees])
        self.assertEqual(response.status_code, 401)
        data = response.json()
        self.assertFalse(data["ok"])
        self.assertEqual(data["code"], "auth")
        self.assertIn("/connexion/", data["login_url"])

    def test_ajax_ranking_flow_and_progression(self):
        self.client.force_login(self.voter)
        ids = [nominee.pk for nominee in self.nominees]
        response = self.ajax_post(self.vote_url, ids)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["created"])
        self.assertEqual(data["voted_count"], 1)
        self.assertEqual(data["total_categories"], 2)
        self.assertFalse(data["all_voted"])
        self.assertEqual(data["progress_percent"], 50.0)
        self.assertEqual(data["next_url"], self.category2.get_absolute_url())
        self.assertEqual(data["next_label"], "Catégorie suivante : Meilleur Shōnen")
        self.assertEqual([item["id"] for item in data["ranking"]], ids)
        self.assertEqual(data["ranking_names"], [nominee.name for nominee in self.nominees])
        self.assertEqual(data["top_nominee"]["name"], self.nominees[0].name)
        self.assertEqual(data["top_nominee"]["position"], 1)

        reordered = list(reversed(ids))
        response = self.ajax_post(self.vote_url, reordered)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertFalse(data["created"])
        self.assertTrue(data["changed"])
        self.assertEqual(data["voted_count"], 1)
        self.assertEqual([item["id"] for item in data["ranking"]], reordered)
        self.assertEqual(Vote.objects.filter(voter=self.voter, category=self.category).count(), 1)

        response = self.ajax_post(self.vote_url2, [nominee.pk for nominee in self.nominees2])
        data = response.json()
        self.assertEqual(data["voted_count"], 2)
        self.assertTrue(data["all_voted"])
        self.assertEqual(data["progress_percent"], 100.0)
        self.assertEqual(data["next_url"], reverse("awards:ballot") + "?complete=1")
        self.assertEqual(data["next_label"], "Voir mon bulletin")

    def test_ajax_refuses_too_short_duplicate_and_foreign_rankings(self):
        self.client.force_login(self.voter)
        ids = [nominee.pk for nominee in self.nominees]
        response = self.ajax_post(self.vote_url, ids[:3])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "ranking_too_short")
        self.assertFalse(Vote.objects.exists())

        response = self.ajax_post(self.vote_url, ids[:3] + [ids[0]])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_ranking")

        response = self.ajax_post(self.vote_url, ids[:3] + [self.nominees2[0].pk])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_ranking")
        self.assertFalse(Vote.objects.exists())

    def test_non_ajax_ranking_saves_and_redirects(self):
        self.client.force_login(self.voter)
        ids = [nominee.pk for nominee in self.nominees]
        response = self.client.post(self.vote_url, {"ranking": ids})
        self.assertRedirects(
            response,
            reverse("awards:category", kwargs={"slug": self.category.slug}),
            fetch_redirect_response=False,
        )
        vote = Vote.objects.get(voter=self.voter, category=self.category)
        self.assertEqual(vote.ranking, ids)

    def test_non_js_rank_selects_are_supported(self):
        self.client.force_login(self.voter)
        payload = {f"rank_{nominee.pk}": str(position) for position, nominee in enumerate(self.nominees, start=1)}
        response = self.client.post(self.vote_url, payload)
        self.assertRedirects(
            response,
            reverse("awards:category", kwargs={"slug": self.category.slug}),
            fetch_redirect_response=False,
        )
        vote = Vote.objects.get(voter=self.voter, category=self.category)
        self.assertEqual(vote.ranking, [nominee.pk for nominee in self.nominees])

        # Duplicate positions are refused and leave the saved ranking untouched.
        payload = {
            f"rank_{self.nominees[0].pk}": "1",
            f"rank_{self.nominees[1].pk}": "1",
            f"rank_{self.nominees[2].pk}": "2",
            f"rank_{self.nominees[3].pk}": "3",
        }
        response = self.client.post(self.vote_url, payload, follow=True)
        self.assertContains(response, "Chaque position ne peut être attribuée")
        vote.refresh_from_db()
        self.assertEqual(vote.ranking, [nominee.pk for nominee in self.nominees])

    def test_vote_refused_outside_window(self):
        self.client.force_login(self.voter)
        ids = ranking_ids(self.category)
        set_edition(timedelta(days=1), timedelta(days=2))
        response = self.ajax_post(self.vote_url, ids)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "not_open")
        self.assertFalse(Vote.objects.exists())

        set_edition(timedelta(days=-2), timedelta(days=-1))
        response = self.ajax_post(self.vote_url, ids)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "closed")
        self.assertFalse(Vote.objects.exists())

    def test_admin_and_blocked_voter_cannot_vote(self):
        ids = [nominee.pk for nominee in self.nominees]
        self.client.force_login(self.admin)
        response = self.ajax_post(self.vote_url, ids)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "forbidden")

        self.client.force_login(self.voter)
        self.voter.is_blocked = True
        self.voter.save(update_fields=["is_blocked"])
        response = self.ajax_post(self.vote_url, ids)
        self.assertIn(response.status_code, {401, 403})
        self.assertFalse(Vote.objects.exists())

    def test_existing_ranking_cannot_be_changed_after_closing(self):
        self.client.force_login(self.voter)
        ids = [nominee.pk for nominee in self.nominees]
        self.ajax_post(self.vote_url, ids)
        set_edition(timedelta(days=-2), timedelta(days=-1))
        response = self.ajax_post(self.vote_url, list(reversed(ids)))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "closed")
        self.assertEqual(Vote.objects.get(voter=self.voter).ranking, ids)

    def test_get_is_not_allowed_on_vote_endpoint(self):
        self.client.force_login(self.voter)
        response = self.client.get(self.vote_url)
        self.assertEqual(response.status_code, 405)

    def test_incomplete_or_inactive_category_cannot_receive_votes(self):
        self.client.force_login(self.voter)
        ids = [nominee.pk for nominee in self.nominees]
        Nominee.objects.filter(pk=self.nominees[3].pk).delete()
        response = self.ajax_post(self.vote_url, ids)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "category_unavailable")

        self.category.is_active = False
        self.category.save(update_fields=["is_active"])
        response = self.client.get(reverse("awards:category", kwargs={"slug": self.category.slug}))
        self.assertEqual(response.status_code, 404)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ScoringTests(TestCase):
    def setUp(self):
        set_edition(timedelta(days=-1), timedelta(days=1))
        self.category = create_category(nominee_count=4)
        self.nominees = list(self.category.nominees.order_by("order"))

    def _voters(self, prefix, count, internal):
        return [create_user(f"{prefix}{i}@example.com", internal=internal) for i in range(count)]

    def _cast(self, voter, ranking):
        Vote.objects.create(voter=voter, category=self.category, ranking=ranking)

    def test_weights_are_65_35(self):
        self.assertEqual(INTERNAL_WEIGHT, 0.65)
        self.assertEqual(EXTERNAL_WEIGHT, 0.35)

    def test_rank_points_and_65_35_weighted_score(self):
        internal = create_user("int@example.com", internal=True)
        external = create_user("ext@example.com", internal=False)
        a, b, c, d = self.nominees
        self._cast(internal, [a.id, b.id, c.id, d.id])
        self._cast(external, [b.id, a.id, d.id, c.id])

        score = category_score(self.category)
        rows = {row["nominee"].id: row for row in score["rows"]}
        self.assertEqual(rows[a.id]["internal_points"], 4)
        self.assertEqual(rows[a.id]["external_points"], 3)
        self.assertEqual(rows[c.id]["internal_points"], 2)
        self.assertEqual(rows[c.id]["external_points"], 1)
        self.assertAlmostEqual(rows[a.id]["internal_pct"], 100.0)
        self.assertAlmostEqual(rows[a.id]["external_pct"], 75.0)
        self.assertAlmostEqual(rows[a.id]["final_pct"], 91.25)
        self.assertAlmostEqual(rows[b.id]["internal_pct"], 75.0)
        self.assertAlmostEqual(rows[b.id]["external_pct"], 100.0)
        self.assertAlmostEqual(rows[b.id]["final_pct"], 83.75)
        self.assertAlmostEqual(rows[c.id]["final_pct"], 41.25)
        self.assertAlmostEqual(rows[d.id]["final_pct"], 33.75)

        self.assertEqual(score["total_votes"], 2)
        self.assertEqual(score["internal_total"], 1)
        self.assertEqual(score["external_total"], 1)
        self.assertEqual(score["rows"][0]["nominee"].id, a.id)
        self.assertTrue(score["rows"][0]["is_winner"])
        self.assertEqual(score["rows"][0]["rank"], 1)
        self.assertEqual(rows[b.id]["rank"], 2)
        self.assertFalse(rows[b.id]["is_winner"])
        self.assertFalse(score["rows"][0]["is_tie"])
        self.assertEqual(score["winner"]["nominee"].id, a.id)

    def test_ranking_points_with_category_of_six_and_unranked_zero(self):
        category = create_category(name="Six nominés", slug="six", nominee_count=6)
        nominees = list(category.nominees.order_by("order"))
        internal = create_user("int6@example.com", internal=True)
        Vote.objects.create(
            voter=internal,
            category=category,
            ranking=[nominee.id for nominee in nominees[:5]],
        )
        rows = {row["nominee"].id: row for row in category_score(category)["rows"]}
        expected_points = [6, 5, 4, 3, 2, 0]
        for nominee, points in zip(nominees, expected_points):
            self.assertEqual(rows[nominee.id]["internal_points"], points)
            self.assertAlmostEqual(rows[nominee.id]["internal_pct"], points / 6 * 100)
            self.assertAlmostEqual(rows[nominee.id]["final_pct"], points / 6 * 100)
        self.assertEqual(rows[nominees[5].id]["rank"], 6)

    def test_50_internal_and_20_external_gives_39_5(self):
        category = create_category(name="Exemple 39,5", slug="exemple-395", nominee_count=6)
        a, b, c, d, e, f = list(category.nominees.order_by("order"))
        internal = create_user("int-ex@example.com", internal=True)
        externals = self._voters("ext-ex", 5, False)
        # Internal: a ranked 4th -> 3 points out of 6 -> 50 %.
        Vote.objects.create(voter=internal, category=category, ranking=[b.id, c.id, d.id, a.id, e.id])
        # External: one voter ranks a first (6 pts), four voters leave a unranked.
        Vote.objects.create(voter=externals[0], category=category, ranking=[a.id, b.id, c.id, d.id, e.id])
        for voter in externals[1:]:
            Vote.objects.create(voter=voter, category=category, ranking=[b.id, c.id, d.id, e.id, f.id])

        rows = {row["nominee"].id: row for row in category_score(category)["rows"]}
        self.assertAlmostEqual(rows[a.id]["internal_pct"], 50.0)
        self.assertAlmostEqual(rows[a.id]["external_pct"], 20.0)
        self.assertAlmostEqual(rows[a.id]["final_pct"], 39.5)

    def test_missing_group_uses_present_group_internal_only(self):
        internals = self._voters("int", 1, True)
        a, b, c, d = self.nominees
        self._cast(internals[0], [a.id, b.id, c.id, d.id])
        score = category_score(self.category)
        rows = {row["nominee"].id: row for row in score["rows"]}
        self.assertIsNone(rows[a.id]["external_pct"])
        self.assertAlmostEqual(rows[a.id]["internal_pct"], 100.0)
        self.assertAlmostEqual(rows[a.id]["final_pct"], 100.0)
        self.assertAlmostEqual(rows[b.id]["final_pct"], 75.0)
        self.assertAlmostEqual(rows[c.id]["final_pct"], 50.0)
        self.assertAlmostEqual(rows[d.id]["final_pct"], 25.0)
        self.assertEqual(score["external_total"], 0)
        self.assertEqual(score["winner"]["nominee"].id, a.id)

    def test_missing_group_uses_present_group_external_only(self):
        externals = self._voters("ext", 1, False)
        a, b, c, d = self.nominees
        self._cast(externals[0], [b.id, a.id, c.id, d.id])
        score = category_score(self.category)
        rows = {row["nominee"].id: row for row in score["rows"]}
        self.assertIsNone(rows[a.id]["internal_pct"])
        self.assertAlmostEqual(rows[b.id]["external_pct"], 100.0)
        self.assertAlmostEqual(rows[b.id]["final_pct"], 100.0)
        self.assertAlmostEqual(rows[a.id]["final_pct"], 75.0)
        self.assertEqual(score["internal_total"], 0)
        self.assertEqual(score["winner"]["nominee"].id, b.id)

    def test_zero_votes_has_no_winner(self):
        score = category_score(self.category)
        self.assertFalse(score["has_votes"])
        self.assertEqual(score["total_votes"], 0)
        self.assertIsNone(score["winner"])
        self.assertIsNone(score["leader"])
        for row in score["rows"]:
            self.assertEqual(row["final_pct"], 0.0)
            self.assertIsNone(row["internal_pct"])
            self.assertIsNone(row["external_pct"])
            self.assertFalse(row["is_winner"])
            self.assertFalse(row["is_tie"])
            self.assertEqual(row["internal_points"], 0)
            self.assertEqual(row["external_points"], 0)

    def test_tie_broken_by_internal_percentage(self):
        internals = self._voters("int", 13, True)
        externals = self._voters("ext", 7, False)
        a, b, c, d = self.nominees
        # 13 internal voters: a leads internal by 1 point (46 vs 45).
        for voter in internals[:7]:
            self._cast(voter, [a.id, b.id, c.id, d.id])
        for voter in internals[7:]:
            self._cast(voter, [b.id, a.id, c.id, d.id])
        # 7 external voters: b leads external by 1 point (25 vs 24).
        for voter in externals[:3]:
            self._cast(voter, [a.id, b.id, c.id, d.id])
        for voter in externals[3:]:
            self._cast(voter, [b.id, a.id, c.id, d.id])

        score = category_score(self.category)
        rows = {row["nominee"].id: row for row in score["rows"]}
        self.assertAlmostEqual(rows[a.id]["final_pct"], 87.5)
        self.assertAlmostEqual(rows[b.id]["final_pct"], 87.5)
        self.assertGreater(rows[a.id]["internal_pct"], rows[b.id]["internal_pct"])
        self.assertLess(rows[a.id]["external_pct"], rows[b.id]["external_pct"])
        self.assertEqual(rows[a.id]["rank"], 1)
        self.assertEqual(rows[b.id]["rank"], 2)
        self.assertTrue(rows[a.id]["is_winner"])
        self.assertFalse(rows[b.id]["is_winner"])
        self.assertFalse(score["rows"][0]["is_tie"])

    def test_exact_tie_shares_rank_and_both_are_winners(self):
        externals = self._voters("ext", 2, False)
        a, b, c, d = self.nominees
        self._cast(externals[0], [a.id, b.id, c.id, d.id])
        self._cast(externals[1], [b.id, a.id, d.id, c.id])

        score = category_score(self.category)
        rows = {row["nominee"].id: row for row in score["rows"]}
        self.assertAlmostEqual(rows[a.id]["final_pct"], 87.5)
        self.assertAlmostEqual(rows[b.id]["final_pct"], 87.5)
        self.assertAlmostEqual(rows[c.id]["final_pct"], 37.5)
        self.assertAlmostEqual(rows[d.id]["final_pct"], 37.5)
        self.assertEqual(rows[a.id]["rank"], 1)
        self.assertEqual(rows[b.id]["rank"], 1)
        self.assertEqual(rows[c.id]["rank"], 3)
        self.assertTrue(rows[a.id]["is_winner"])
        self.assertTrue(rows[b.id]["is_winner"])
        self.assertTrue(rows[a.id]["is_tie"])
        self.assertTrue(rows[b.id]["is_tie"])
        self.assertFalse(rows[c.id]["is_winner"])
        self.assertTrue(score["winner"]["is_tie"])

    def test_scores_follow_profile_correction(self):
        internal = create_user("int@example.com", internal=True)
        external = create_user("ext@example.com", internal=False)
        a, b, c, d = self.nominees
        self._cast(internal, [a.id, b.id, c.id, d.id])
        self._cast(external, [b.id, a.id, d.id, c.id])

        score = category_score(self.category)
        rows = {row["nominee"].id: row for row in score["rows"]}
        self.assertAlmostEqual(rows[a.id]["final_pct"], 91.25)
        self.assertAlmostEqual(rows[b.id]["final_pct"], 83.75)

        external.is_internal = True
        external.save(update_fields=["is_internal"])
        score = category_score(self.category)
        rows = {row["nominee"].id: row for row in score["rows"]}
        self.assertEqual(score["external_total"], 0)
        self.assertAlmostEqual(rows[a.id]["final_pct"], 87.5)
        self.assertAlmostEqual(rows[b.id]["final_pct"], 87.5)
        self.assertAlmostEqual(rows[c.id]["final_pct"], 37.5)
        self.assertAlmostEqual(rows[d.id]["final_pct"], 37.5)
        self.assertEqual(rows[a.id]["rank"], 1)
        self.assertEqual(rows[b.id]["rank"], 1)
        self.assertTrue(rows[a.id]["is_tie"])
        self.assertTrue(rows[b.id]["is_tie"])


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ResultsVisibilityTests(TestCase):
    def setUp(self):
        self.category = create_category()
        self.nominees = list(self.category.nominees.order_by("order"))
        self.voter = create_user("voter@example.com")
        set_edition(timedelta(days=-1), timedelta(days=1))
        Vote.objects.create(
            voter=self.voter,
            category=self.category,
            ranking=[nominee.id for nominee in self.nominees],
        )

    def test_results_sealed_while_vote_is_open(self):
        response = self.client.get(reverse("awards:results"))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["published"])
        self.assertEqual(response.context["categories_results"], [])
        self.assertContains(response, "secrets")
        self.assertNotContains(response, self.nominees[0].name)

    def test_results_stay_sealed_while_open_even_if_flag_is_set(self):
        Edition.objects.filter(pk=1).update(results_published=True)
        response = self.client.get(reverse("awards:results"))
        self.assertFalse(response.context["published"])

    def test_closed_but_unpublished_results_stay_sealed(self):
        set_edition(timedelta(days=-2), timedelta(days=-1), published=False)
        response = self.client.get(reverse("awards:results"))
        self.assertFalse(response.context["published"])
        self.assertEqual(response.context["categories_results"], [])
        home = self.client.get(reverse("awards:home"))
        self.assertEqual(home.context["winners"], [])

    def test_published_after_closure_shows_results_everywhere(self):
        set_edition(timedelta(days=-2), timedelta(days=-1), published=True)
        response = self.client.get(reverse("awards:results"))
        self.assertTrue(response.context["published"])
        self.assertEqual(len(response.context["categories_results"]), 1)
        self.assertContains(response, self.nominees[0].name)
        self.assertContains(response, "100,0 %")
        self.assertNotContains(response, "65 %")
        self.assertNotContains(response, "35 %")
        self.assertNotContains(response, "60 %")
        self.assertNotContains(response, "40 %")

        home = self.client.get(reverse("awards:home"))
        self.assertEqual(len(home.context["winners"]), 1)
        self.assertEqual(home.context["winners"][0]["winner"]["nominee"].id, self.nominees[0].id)

        detail = self.client.get(
            reverse("awards:category", kwargs={"slug": self.category.slug})
        )
        self.assertTrue(detail.context["show_result_badges"])
        winners = [n for n in detail.context["nominees"] if getattr(n, "is_winner", False)]
        self.assertEqual([n.id for n in winners], [self.nominees[0].id])


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PublicPagesTests(TestCase):
    def setUp(self):
        set_edition(timedelta(days=-1), timedelta(days=1))
        self.category = create_category(order=1)
        self.hidden = create_category(name="Catégorie cachée", slug="cachee", nominee_count=3, order=2)
        self.inactive = create_category(
            name="Catégorie inactive", slug="inactive", nominee_count=4, is_active=False, order=3
        )
        self.voter = create_user("voter@example.com")
        self.nominees = list(self.category.nominees.order_by("order"))

    def test_home_and_categories_only_show_ready_active_categories(self):
        response = self.client.get(reverse("awards:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.category.name)
        self.assertNotContains(response, self.hidden.name)
        self.assertNotContains(response, self.inactive.name)
        self.assertEqual(response.context["total_nominees"], 4)

        response = self.client.get(reverse("awards:categories"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c.id for c in response.context["categories"]], [self.category.id])
        self.assertEqual(response.context["group_counts"]["works"], 1)

    def test_category_detail_visibility_and_ranking_context(self):
        url = reverse("awards:category", kwargs={"slug": self.category.slug})
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["anonymous_open"])
        self.assertFalse(response.context["can_vote"])
        self.assertEqual(response.context["min_ranked"], 4)
        self.assertEqual(response.context["nominee_count"], 4)
        self.assertEqual(response.context["user_ranking_ids"], [])
        self.assertContains(response, self.category.nominees.first().name)
        self.assertContains(response, 'data-min-rank="4"')
        self.assertContains(response, 'data-all-voted="false"')

        self.client.force_login(self.voter)
        saved = [self.nominees[2].id, self.nominees[0].id, self.nominees[1].id, self.nominees[3].id]
        Vote.objects.create(voter=self.voter, category=self.category, ranking=saved)
        response = self.client.get(url)
        self.assertTrue(response.context["can_vote"])
        self.assertEqual(response.context["user_ranking_ids"], saved)
        self.assertEqual([n.id for n in response.context["user_ranking"]], saved)
        self.assertIn("1. " + self.nominees[2].name, response.context["ranking_summary"])
        self.assertContains(response, 'data-initial-ranking="[%s]"' % ",".join(map(str, saved)))
        self.assertContains(response, 'data-all-voted="true"')

        response = self.client.get(reverse("awards:category", kwargs={"slug": "inconnue"}))
        self.assertEqual(response.status_code, 404)
        response = self.client.get(reverse("awards:category", kwargs={"slug": self.hidden.slug}))
        self.assertEqual(response.status_code, 404)
        response = self.client.get(reverse("awards:category", kwargs={"slug": self.inactive.slug}))
        self.assertEqual(response.status_code, 404)

    def test_category_with_six_nominees_requires_five(self):
        category = create_category(name="Six", slug="six", nominee_count=6, order=4)
        self.client.force_login(self.voter)
        response = self.client.get(reverse("awards:category", kwargs={"slug": category.slug}))
        self.assertEqual(response.context["min_ranked"], 5)
        self.assertEqual(response.context["nominee_count"], 6)
        self.assertContains(response, 'data-min-rank="5"')

    def test_ballot_requires_login_and_renders_ranking_summary(self):
        ballot_url = reverse("awards:ballot")
        response = self.client.get(ballot_url)
        self.assertRedirects(
            response,
            reverse("accounts:voter_login") + "?" + urlencode({"next": ballot_url}),
            fetch_redirect_response=False,
        )

        self.client.force_login(self.voter)
        saved = [self.nominees[1].id, self.nominees[0].id, self.nominees[2].id, self.nominees[3].id]
        Vote.objects.create(voter=self.voter, category=self.category, ranking=saved)
        response = self.client.get(ballot_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["voted_count"], 1)
        self.assertEqual(response.context["total_categories"], 1)
        self.assertTrue(response.context["all_voted"])
        category = response.context["categories"][0]
        self.assertTrue(category.voted)
        self.assertEqual(category.ranking_count, 4)
        self.assertEqual(category.user_vote.id, self.nominees[1].id)
        self.assertContains(response, self.nominees[1].name)
        self.assertContains(response, self.nominees[0].name)
        self.assertContains(response, self.nominees[2].name)
        self.assertContains(response, "1 autre")

    def test_admin_ballot_redirects_to_public_home(self):
        admin = create_user("admin@example.com", role=User.Role.ADMIN)
        self.client.force_login(admin)
        response = self.client.get(reverse("awards:ballot"))
        self.assertRedirects(response, reverse("awards:home"), fetch_redirect_response=False)

    def test_public_pages_never_link_to_admin_space(self):
        admin = create_user("admin@example.com", role=User.Role.ADMIN)
        public_urls = [
            reverse("awards:home"),
            reverse("awards:categories"),
            reverse("awards:category", kwargs={"slug": self.category.slug}),
            reverse("awards:ballot"),
            reverse("awards:results"),
            reverse("awards:rules"),
            reverse("accounts:voter_login"),
            reverse("accounts:demo_login"),
        ]
        admin_urls = [
            reverse("dashboard:login"),
            reverse("dashboard:overview"),
            "/espace-organisateurs/",
        ]
        for actor in (None, self.voter, admin):
            if actor is None:
                self.client.logout()
            else:
                self.client.force_login(actor)
            for url in public_urls:
                response = self.client.get(url, follow=True)
                self.assertEqual(response.status_code, 200, f"{url} for {actor}")
                html = response.content.decode()
                for admin_url in admin_urls:
                    self.assertNotIn(admin_url, html, f"{url} leaks {admin_url} for {actor}")

    def test_vote_page_disabled_outside_window(self):
        set_edition(timedelta(days=1), timedelta(days=2))
        self.client.force_login(self.voter)
        response = self.client.get(reverse("awards:category", kwargs={"slug": self.category.slug}))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["can_vote"])
        self.assertFalse(response.context["anonymous_open"])

    def test_rules_page_explains_ranking_without_weighting_percentages(self):
        response = self.client.get(reverse("awards:rules"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "au minimum un top 5")
        self.assertContains(response, "pondération")
        self.assertContains(response, "pas communiqués aux votants")
        for forbidden in ["60 %", "40 %", "65 %", "35 %", "60/40", "65/35", "pèse", "pèsera"]:
            self.assertNotContains(response, forbidden)

    def test_voter_facing_pages_do_not_leak_weighting_percentages(self):
        forbidden = ["60 %", "40 %", "65 %", "35 %", "60/40", "65/35", "pèse", "pèsera"]
        self.client.force_login(self.voter)
        Vote.objects.create(
            voter=self.voter,
            category=self.category,
            ranking=[nominee.id for nominee in self.nominees],
        )
        for name, kwargs in [
            ("awards:home", {}),
            ("awards:categories", {}),
            ("awards:category", {"slug": self.category.slug}),
            ("awards:ballot", {}),
            ("awards:results", {}),
            ("awards:rules", {}),
            ("accounts:voter_login", {}),
            ("accounts:demo_login", {}),
        ]:
            response = self.client.get(reverse(name, kwargs=kwargs))
            self.assertIn(response.status_code, {200, 302}, name)
            if response.status_code == 200:
                html = response.content.decode()
                for forbidden_item in forbidden:
                    self.assertNotIn(forbidden_item, html, f"{name} leaks {forbidden_item!r}")

    def test_anonymous_pages_do_not_leak_weighting_percentages(self):
        forbidden = ["60 %", "40 %", "65 %", "35 %", "60/40", "65/35", "pèse", "pèsera"]
        for name, kwargs in [
            ("awards:home", {}),
            ("awards:categories", {}),
            ("awards:category", {"slug": self.category.slug}),
            ("awards:results", {}),
            ("awards:rules", {}),
            ("accounts:voter_login", {}),
            ("accounts:demo_login", {}),
        ]:
            response = self.client.get(reverse(name, kwargs=kwargs))
            self.assertEqual(response.status_code, 200, name)
            html = response.content.decode()
            for forbidden_item in forbidden:
                self.assertNotIn(forbidden_item, html, f"{name} leaks {forbidden_item!r}")

    def test_blocked_voter_does_not_see_voting_form(self):
        self.client.force_login(self.voter)
        self.voter.is_blocked = True
        self.voter.save(update_fields=["is_blocked"])
        response = self.client.get(
            reverse("awards:category", kwargs={"slug": self.category.slug}), follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ParticipationStatsTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        Edition.objects.update_or_create(
            pk=1,
            defaults={
                "opens_at": self.now - timedelta(days=2),
                "closes_at": self.now + timedelta(days=2),
                "results_published": False,
            },
        )
        self.cat1 = create_category(name="Catégorie 1", slug="cat-1", order=1)
        self.cat2 = create_category(name="Catégorie 2", slug="cat-2", order=2)

    def test_participation_aggregates_without_revealing_ballots(self):
        i1, i2, i3 = [create_user(f"i{i}@example.com", internal=True) for i in range(3)]
        e1, e2 = [create_user(f"e{i}@example.com", internal=False) for i in range(2)]
        a1, b1, c1, d1 = list(self.cat1.nominees.order_by("order"))
        a2, b2, c2, d2 = list(self.cat2.nominees.order_by("order"))
        Vote.objects.create(voter=i1, category=self.cat1, ranking=[a1.id, b1.id, c1.id, d1.id])
        Vote.objects.create(voter=i1, category=self.cat2, ranking=[a2.id, b2.id, c2.id, d2.id])
        Vote.objects.create(voter=i2, category=self.cat1, ranking=[b1.id, a1.id, c1.id, d1.id])
        Vote.objects.create(voter=e1, category=self.cat2, ranking=[b2.id, a2.id, c2.id, d2.id])

        stats = participation_stats(self.now)
        self.assertEqual(stats["registered_total"], 5)
        self.assertEqual(stats["registered_internal"], 3)
        self.assertEqual(stats["registered_external"], 2)
        self.assertEqual(stats["voters_who_voted"], 3)
        self.assertEqual(stats["voted_internal"], 2)
        self.assertEqual(stats["voted_external"], 1)
        self.assertEqual(stats["total_votes"], 4)
        self.assertAlmostEqual(stats["participation_rate"], 60.0)
        self.assertAlmostEqual(stats["internal_share"], 200 / 3, places=4)

        per_category = {item["category"].id: item for item in stats["per_category"]}
        self.assertEqual(per_category[self.cat1.id]["votes"], 2)
        self.assertEqual(per_category[self.cat1.id]["internal"], 2)
        self.assertEqual(per_category[self.cat1.id]["external"], 0)
        self.assertAlmostEqual(per_category[self.cat1.id]["coverage"], 40.0)
        self.assertEqual(per_category[self.cat2.id]["internal"], 1)
        self.assertEqual(per_category[self.cat2.id]["external"], 1)

        self.assertEqual(sum(day["count"] for day in stats["daily"]), 4)
        self.assertGreaterEqual(len(stats["daily"]), 3)
        self.assertEqual(len(stats["hour_hist"]), 24)
        self.assertEqual(sum(hour["count"] for hour in stats["hour_hist"]), 4)
        # Ballots are anonymous in aggregates: no voter or nominee mapping is exposed.
        self.assertNotIn("votes", stats)
        for item in stats["per_category"]:
            self.assertEqual(
                set(item.keys()),
                {"category", "votes", "internal", "external", "coverage"},
            )

    def test_suspicious_hourly_spike_is_detected(self):
        self.now = self.now.replace(minute=0, second=0, microsecond=0)
        voters = [create_user(f"spike{i}@example.com") for i in range(16)]
        nominee_ids = ranking_ids(self.cat1)
        base = timezone.localtime(self.now)
        # 8 votes during one hour, 8 votes spread over the 8 previous hours.
        for index, voter in enumerate(voters[:8]):
            Vote.objects.create(
                voter=voter,
                category=self.cat1,
                ranking=nominee_ids,
                created_at=base - timedelta(hours=8 - index),
            )
        for voter in voters[8:]:
            Vote.objects.create(
                voter=voter,
                category=self.cat1,
                ranking=nominee_ids,
                created_at=base,
            )

        stats = participation_stats(self.now)
        self.assertEqual(stats["total_votes"], 16)
        self.assertTrue(stats["spikes"])
        peak = stats["spikes"][0]
        self.assertEqual(peak["count"], 8)
        self.assertEqual(peak["distinct_voters"], 8)
        self.assertGreater(peak["ratio"], 1)
        self.assertEqual(
            peak["start"].hour,
            (base.hour),
        )
        top_hours = [hour for hour in stats["hour_hist"] if hour["count"] == 8]
        self.assertEqual(len(top_hours), 1)

    def test_stats_work_without_any_vote(self):
        stats = participation_stats(self.now)
        self.assertEqual(stats["total_votes"], 0)
        self.assertFalse(stats["has_votes"])
        self.assertEqual(stats["spikes"], [])
        self.assertEqual(sum(day["count"] for day in stats["daily"]), 0)
        self.assertEqual(stats["participation_rate"], 0.0)


class HealthCheckTests(TestCase):
    def test_health_endpoints_return_ok(self):
        for name in ("healthz", "health"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["status"], "ok")
            self.assertEqual(data["database"], "ok")
