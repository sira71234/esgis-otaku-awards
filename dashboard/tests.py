import shutil
import tempfile
from datetime import timedelta
from urllib.parse import urlencode

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import ClubInvite, User
from accounts.services import ORGANIZER_GROUP
from awards.models import AuditLog, Anime, Category, Edition, Nominee, Vote

# 1x1 transparent GIF, accepted by Django's ImageField / Pillow validation.
GIF_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


def make_gif(name="cover.gif"):
    return SimpleUploadedFile(name, GIF_BYTES, content_type="image/gif")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DashboardBase(TestCase):
    @classmethod
    def setUpClass(cls):
        cls._media = tempfile.mkdtemp()
        cls._media_override = override_settings(MEDIA_ROOT=cls._media)
        cls._media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)

    def setUp(self):
        self.now = timezone.now()
        self.edition = Edition.objects.update_or_create(
            pk=1,
            defaults={
                "opens_at": self.now - timedelta(days=1),
                "closes_at": self.now + timedelta(days=1),
                "results_published": False,
                "results_published_at": None,
            },
        )[0]
        self.super_admin = User.objects.create_superuser(
            email="super@otaku.esgis",
            password="MotDePasse2026!",
            display_name="Afi Mensah",
        )
        self.admin = User.objects.create_user(
            email="admin@otaku.esgis",
            password="MotDePasse2026!",
            display_name="Kodjo Amevor",
            role=User.Role.ADMIN,
        )
        self.internal = User.objects.create_user(
            email="interne@example.com",
            display_name="Interne Un",
            is_internal=True,
        )
        self.external = User.objects.create_user(
            email="externe@example.com",
            display_name="Externe Un",
            is_internal=False,
        )
        self.cat1 = self.make_category("Meilleur Anime", "meilleur-anime", order=1)
        self.cat2 = self.make_category("Meilleur Shōnen", "meilleur-shonen", order=2)

    def make_category(self, name, slug, nominee_count=4, order=1, **extra):
        category = Category.objects.create(name=name, slug=slug, order=order, **extra)
        for index in range(1, nominee_count + 1):
            Nominee.objects.create(category=category, name=f"Nominé {index} {name}", order=index)
        return category

    def close_edition(self, published=False):
        Edition.objects.filter(pk=1).update(
            opens_at=self.now - timedelta(days=2),
            closes_at=self.now - timedelta(days=1),
            results_published=published,
            results_published_at=self.now - timedelta(hours=12) if published else None,
        )
        self.edition.refresh_from_db()

    def schedule_payload(self, opens, closes):
        return {
            "opens_at": timezone.localtime(opens).strftime("%Y-%m-%dT%H:%M"),
            "closes_at": timezone.localtime(closes).strftime("%Y-%m-%dT%H:%M"),
        }


class AccessControlTests(DashboardBase):
    def test_anonymous_is_redirected_to_login_with_next(self):
        url = reverse("dashboard:overview")
        response = self.client.get(url)
        expected = reverse("dashboard:login") + "?" + urlencode({"next": url})
        self.assertRedirects(response, expected, fetch_redirect_response=False)

        response = self.client.get(reverse("dashboard:scores"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("dashboard:login"), response.url)

    def test_voter_is_forbidden_from_all_dashboard_pages(self):
        self.client.force_login(self.external)
        for name in [
            "overview",
            "participation",
            "scores",
            "categories",
            "animes",
            "accounts",
            "journal",
        ]:
            response = self.client.get(reverse(f"dashboard:{name}"))
            self.assertEqual(response.status_code, 403, name)
            self.assertContains(response, "Espace réservé aux organisateurs", status_code=403)
        for name in ["admins", "schedule"]:
            response = self.client.get(reverse(f"dashboard:{name}"))
            self.assertEqual(response.status_code, 403, name)
            self.assertContains(response, "Réservé au super admin", status_code=403)

    def test_admin_can_access_common_pages_but_not_super_admin_pages(self):
        self.client.force_login(self.admin)
        for name in ["overview", "participation", "scores", "categories", "animes", "accounts", "journal"]:
            response = self.client.get(reverse(f"dashboard:{name}"))
            self.assertEqual(response.status_code, 200, name)
        for name in ["admins", "schedule"]:
            response = self.client.get(reverse(f"dashboard:{name}"))
            self.assertEqual(response.status_code, 403, name)
        response = self.client.get(
            reverse("dashboard:account_edit", kwargs={"pk": self.external.pk})
        )
        self.assertEqual(response.status_code, 403)

    def test_admin_scores_are_locked_during_vote_and_super_sees_live(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:scores"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["locked"])
        self.assertFalse(response.context["live_preview"])
        self.assertEqual(response.context["scores"], [])
        self.assertContains(response, "Scores verrouillés")

        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("dashboard:scores"))
        self.assertFalse(response.context["locked"])
        self.assertTrue(response.context["live_preview"])
        self.assertEqual(len(response.context["scores"]), 2)
        self.assertContains(response, "Aperçu en direct")
        self.assertContains(response, "65 %")
        self.assertContains(response, "35 %")
        self.assertNotContains(response, "60 %")
        self.assertNotContains(response, "40 %")

    def test_admin_scores_unlock_after_closure(self):
        self.close_edition(published=False)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:scores"))
        self.assertFalse(response.context["locked"])
        self.assertEqual(len(response.context["scores"]), 2)
        self.assertFalse(response.context["published"])

    def test_overview_live_scores_visibility(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:overview"))
        self.assertFalse(response.context["can_see_scores"])
        self.assertEqual(response.context["live_leaders"], [])

        self.client.force_login(self.super_admin)
        response = self.client.get(reverse("dashboard:overview"))
        self.assertTrue(response.context["can_see_scores"])
        self.assertTrue(response.context["live_preview"])
        self.assertEqual(len(response.context["live_leaders"]), 2)

        self.close_edition()
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:overview"))
        self.assertTrue(response.context["can_see_scores"])
        self.assertEqual(len(response.context["live_leaders"]), 2)

    def test_blocked_admin_is_kicked_out(self):
        self.client.force_login(self.admin)
        self.admin.is_blocked = True
        self.admin.save(update_fields=["is_blocked"])
        response = self.client.get(reverse("dashboard:overview"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("dashboard:login"), response.url)
        self.assertNotIn("_auth_user_id", self.client.session)


class AdminLoginTests(DashboardBase):
    def test_login_page_and_demo_hint(self):
        response = self.client.get(reverse("dashboard:login"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["show_demo_hint"])
        self.assertContains(response, "Comptes de démonstration")

    @override_settings(DEMO_AUTH=False, GOOGLE_ENABLED=True)
    def test_demo_hint_hidden_when_demo_auth_disabled(self):
        response = self.client.get(reverse("dashboard:login"))
        self.assertFalse(response.context["show_demo_hint"])
        self.assertNotContains(response, "Comptes de démonstration")

    def test_super_admin_login_and_audit_log(self):
        response = self.client.post(
            reverse("dashboard:login"),
            {"username": self.super_admin.email, "password": "MotDePasse2026!"},
        )
        self.assertRedirects(response, reverse("dashboard:overview"), fetch_redirect_response=False)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertTrue(
            AuditLog.objects.filter(action="Connexion aux coulisses", actor=self.super_admin).exists()
        )

    def test_admin_login_and_safe_next(self):
        url = reverse("dashboard:participation")
        response = self.client.post(
            reverse("dashboard:login"),
            {"username": self.admin.email, "password": "MotDePasse2026!", "next": url},
        )
        self.assertRedirects(response, url, fetch_redirect_response=False)

        self.client.post(reverse("accounts:logout"))
        response = self.client.post(
            reverse("dashboard:login"),
            {
                "username": self.admin.email,
                "password": "MotDePasse2026!",
                "next": "https://evil.example/",
            },
        )
        self.assertRedirects(response, reverse("dashboard:overview"), fetch_redirect_response=False)

    def test_voter_credentials_are_rejected(self):
        self.external.set_password("MotDePasse2026!")
        self.external.save()
        response = self.client.post(
            reverse("dashboard:login"),
            {"username": self.external.email, "password": "MotDePasse2026!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "pas accès")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_blocked_admin_cannot_login(self):
        self.admin.is_blocked = True
        self.admin.save(update_fields=["is_blocked"])
        response = self.client.post(
            reverse("dashboard:login"),
            {"username": self.admin.email, "password": "MotDePasse2026!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(response, "compte est bloqué")

    def test_wrong_password_is_rejected(self):
        response = self.client.post(
            reverse("dashboard:login"),
            {"username": self.admin.email, "password": "MauvaisMotDePasse!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "E-mail ou mot de passe incorrect")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logged_in_admin_visiting_login_goes_to_overview(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:login"))
        self.assertRedirects(response, reverse("dashboard:overview"), fetch_redirect_response=False)


class AdminManagementTests(DashboardBase):
    def test_super_admin_creates_admin_with_organizer_permissions(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(
            reverse("dashboard:admins"),
            {
                "display_name": "Nouvelle Admin",
                "email": "nouvelle.admin@otaku.esgis",
                "password1": "TrèsFort2026!x",
                "password2": "TrèsFort2026!x",
            },
        )
        self.assertRedirects(response, reverse("dashboard:admins"), fetch_redirect_response=False)
        created = User.objects.get(email="nouvelle.admin@otaku.esgis")
        self.assertEqual(created.role, User.Role.ADMIN)
        self.assertTrue(created.is_staff)
        self.assertFalse(created.is_superuser)
        self.assertFalse(created.is_internal)
        self.assertTrue(created.groups.filter(name=ORGANIZER_GROUP).exists())
        self.assertTrue(AuditLog.objects.filter(action="Admin créé", actor=self.super_admin).exists())

        # The new admin can open Django admin for allowed models, but not see votes.
        self.client.force_login(created)
        self.assertEqual(self.client.get("/django-admin/").status_code, 200)
        self.assertEqual(self.client.get("/django-admin/awards/category/").status_code, 200)
        self.assertEqual(self.client.get("/django-admin/awards/vote/").status_code, 404)

    def test_admin_creation_validates_email_password_and_confirmation(self):
        self.client.force_login(self.super_admin)
        url = reverse("dashboard:admins")
        response = self.client.post(
            url,
            {
                "display_name": "Doublon",
                "email": self.admin.email,
                "password1": "TrèsFort2026!x",
                "password2": "TrèsFort2026!x",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "compte existe déjà")

        response = self.client.post(
            url,
            {
                "display_name": "Faible",
                "email": "faible@otaku.esgis",
                "password1": "123",
                "password2": "123",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="faible@otaku.esgis").exists())

        response = self.client.post(
            url,
            {
                "display_name": "Confusion",
                "email": "confusion@otaku.esgis",
                "password1": "TrèsFort2026!x",
                "password2": "AutreMotDePasse2026!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ne correspondent pas")
        self.assertFalse(User.objects.filter(email="confusion@otaku.esgis").exists())

    def test_admin_cannot_access_admin_creation(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboard:admins")).status_code, 403)
        self.assertEqual(self.client.post(reverse("dashboard:admins"), {}).status_code, 403)

    def test_super_admin_corrects_voter_profile(self):
        self.client.force_login(self.super_admin)
        url = reverse("dashboard:account_edit", kwargs={"pk": self.external.pk})
        response = self.client.post(
            url,
            {
                "display_name": "Externe Corrigé",
                "email": self.external.email,
                "is_internal": "on",
            },
        )
        self.assertRedirects(response, reverse("dashboard:accounts"), fetch_redirect_response=False)
        self.external.refresh_from_db()
        self.assertTrue(self.external.is_internal)
        self.assertEqual(self.external.display_name, "Externe Corrigé")
        log = AuditLog.objects.filter(action="Profil corrigé").first()
        self.assertIsNotNone(log)
        self.assertEqual(log.details.get("profil"), "interne")

        response = self.client.post(
            url,
            {"display_name": "Externe Corrigé", "email": self.external.email},
        )
        self.external.refresh_from_db()
        self.assertFalse(self.external.is_internal)
        self.assertEqual(response.status_code, 302)

    def test_account_edit_rejects_duplicate_email_and_admin_cannot_edit(self):
        self.client.force_login(self.super_admin)
        url = reverse("dashboard:account_edit", kwargs={"pk": self.external.pk})
        response = self.client.post(
            url,
            {"display_name": "Externe", "email": self.internal.email, "is_internal": "on"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "déjà utilisée")
        self.external.refresh_from_db()
        self.assertEqual(self.external.email, "externe@example.com")

        # Editing an organizer account never exposes is_internal.
        admin_url = reverse("dashboard:account_edit", kwargs={"pk": self.admin.pk})
        response = self.client.get(admin_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("is_internal", response.context["form"].fields)
        response = self.client.post(
            admin_url,
            {"display_name": "Admin Renommé", "email": self.admin.email},
        )
        self.assertEqual(response.status_code, 302)
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.display_name, "Admin Renommé")
        self.assertFalse(self.admin.is_internal)

        self.client.force_login(self.admin)
        response = self.client.post(
            url,
            {"display_name": "Pirate", "email": self.external.email},
        )
        self.assertEqual(response.status_code, 403)

    def test_super_admin_blocks_and_unblocks_accounts(self):
        Vote.objects.create(
            voter=self.external, category=self.cat1, ranking=[self.cat1.nominees.first().pk]
        )
        self.client.force_login(self.super_admin)
        url = reverse("dashboard:account_toggle_block", kwargs={"pk": self.external.pk})
        response = self.client.post(url)
        self.assertRedirects(response, reverse("dashboard:accounts"), fetch_redirect_response=False)
        self.external.refresh_from_db()
        self.assertTrue(self.external.is_blocked)
        self.assertEqual(Vote.objects.filter(voter=self.external).count(), 1)
        self.assertTrue(AuditLog.objects.filter(action="Compte bloqué").exists())

        response = self.client.post(url)
        self.external.refresh_from_db()
        self.assertFalse(self.external.is_blocked)
        self.assertTrue(AuditLog.objects.filter(action="Compte débloqué").exists())

    def test_super_admin_cannot_block_self_or_other_super_admin(self):
        second_super = User.objects.create_superuser(
            email="super2@otaku.esgis", password="MotDePasse2026!", display_name="Second Super"
        )
        self.client.force_login(self.super_admin)
        for target in (self.super_admin, second_super):
            response = self.client.post(
                reverse("dashboard:account_toggle_block", kwargs={"pk": target.pk}), follow=True
            )
            target.refresh_from_db()
            self.assertFalse(target.is_blocked)
        self.assertContains(response, "ne peut pas être bloqué")

    def test_accounts_list_filters_and_search(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:accounts"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["counts"]["all"], 4)
        self.assertEqual(response.context["counts"]["voters"], 2)
        self.assertEqual(response.context["counts"]["internal"], 1)
        self.assertEqual(response.context["counts"]["external"], 1)
        self.assertEqual(response.context["counts"]["admins"], 2)

        response = self.client.get(reverse("dashboard:accounts") + "?tab=internal")
        self.assertEqual([u.email for u in response.context["accounts"]], [self.internal.email])

        response = self.client.get(reverse("dashboard:accounts") + "?tab=admins&q=Kodjo")
        self.assertEqual([u.email for u in response.context["accounts"]], [self.admin.email])

        response = self.client.get(reverse("dashboard:accounts") + "?tab=inconnu")
        self.assertEqual(response.context["tab"], "all")

        self.assertContains(response, "Lecture seule")


class ScheduleAndPublicationTests(DashboardBase):
    def test_super_admin_can_update_schedule(self):
        self.client.force_login(self.super_admin)
        opens = (timezone.localtime(self.now) + timedelta(days=2)).replace(second=0, microsecond=0)
        closes = opens + timedelta(days=10)
        response = self.client.post(reverse("dashboard:schedule"), self.schedule_payload(opens, closes))
        self.assertRedirects(response, reverse("dashboard:schedule"), fetch_redirect_response=False)
        self.edition.refresh_from_db()
        self.assertEqual(self.edition.opens_at, opens)
        self.assertEqual(self.edition.closes_at, closes)
        self.assertEqual(self.edition.updated_by, self.super_admin)
        self.assertTrue(AuditLog.objects.filter(action="Programmation du vote").exists())

    def test_schedule_rejects_closure_before_opening(self):
        self.client.force_login(self.super_admin)
        opens = timezone.localtime(self.now) + timedelta(days=2)
        closes = opens - timedelta(hours=1)
        response = self.client.post(reverse("dashboard:schedule"), self.schedule_payload(opens, closes))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "postérieure")
        self.assertContains(response, "La clôture doit être postérieure", count=1)
        self.edition.refresh_from_db()
        self.assertLess(self.edition.closes_at, self.now + timedelta(days=2))

    def test_schedule_rejects_unready_or_missing_active_categories(self):
        Category.objects.create(name="Brouillon", slug="brouillon", is_active=True, order=3)
        self.client.force_login(self.super_admin)
        opens = timezone.localtime(self.now) + timedelta(days=1)
        closes = opens + timedelta(days=5)
        response = self.client.post(reverse("dashboard:schedule"), self.schedule_payload(opens, closes))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Complète (4 à 15 nominés) ou désactive")
        self.assertContains(response, "Brouillon")

        Category.objects.filter(slug="brouillon").update(is_active=False)
        Category.objects.filter(pk__in=[self.cat1.pk, self.cat2.pk]).update(is_active=False)
        response = self.client.post(reverse("dashboard:schedule"), self.schedule_payload(opens, closes))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Active au moins une catégorie")

    def test_schedule_can_close_vote_even_with_unready_categories(self):
        Category.objects.create(name="Brouillon", slug="brouillon", is_active=True, order=3)
        self.client.force_login(self.super_admin)
        opens = timezone.localtime(self.now) - timedelta(days=2)
        closes = timezone.localtime(self.now) - timedelta(hours=1)
        response = self.client.post(reverse("dashboard:schedule"), self.schedule_payload(opens, closes))
        self.assertRedirects(response, reverse("dashboard:schedule"), fetch_redirect_response=False)
        self.edition.refresh_from_db()
        self.assertEqual(self.edition.state(), Edition.State.CLOSED)

    def test_rescheduling_open_vote_requires_unpublishing(self):
        Edition.objects.filter(pk=1).update(results_published=True)
        self.client.force_login(self.super_admin)
        opens = timezone.localtime(self.now) - timedelta(days=1)
        closes = timezone.localtime(self.now) + timedelta(days=5)
        response = self.client.post(reverse("dashboard:schedule"), self.schedule_payload(opens, closes))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dépublie-le avant de replanifier")
        self.edition.refresh_from_db()
        self.assertLess(self.edition.closes_at, self.now + timedelta(days=2))

    def test_admin_cannot_change_schedule(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboard:schedule")).status_code, 403)
        response = self.client.post(
            reverse("dashboard:schedule"),
            {"opens_at": "2026-01-01T09:00", "closes_at": "2026-01-02T09:00"},
        )
        self.assertEqual(response.status_code, 403)
        self.edition.refresh_from_db()
        self.assertGreater(self.edition.closes_at, self.now)

    def test_publication_requires_closure_and_super_admin(self):
        self.client.force_login(self.super_admin)
        response = self.client.post(reverse("dashboard:results_publish"), follow=True)
        self.edition.refresh_from_db()
        self.assertFalse(self.edition.results_published)
        self.assertContains(response, "après la clôture")

        self.client.force_login(self.admin)
        self.close_edition()
        response = self.client.post(reverse("dashboard:results_publish"))
        self.assertEqual(response.status_code, 403)
        self.edition.refresh_from_db()
        self.assertFalse(self.edition.results_published)

    def test_super_admin_publishes_and_unpublishes_results(self):
        self.close_edition()
        self.client.force_login(self.super_admin)
        schedule_page = self.client.get(reverse("dashboard:schedule"))
        self.assertTrue(schedule_page.context["can_publish"])
        self.assertFalse(schedule_page.context["published"])

        response = self.client.post(reverse("dashboard:results_publish"))
        self.assertRedirects(response, reverse("dashboard:schedule"), fetch_redirect_response=False)
        self.edition.refresh_from_db()
        self.assertTrue(self.edition.results_published)
        self.assertIsNotNone(self.edition.results_published_at)
        self.assertTrue(AuditLog.objects.filter(action="Palmarès publié").exists())

        results_page = self.client.get(reverse("awards:results"))
        self.assertTrue(results_page.context["published"])

        # Publishing again is a no-op.
        response = self.client.post(reverse("dashboard:results_publish"), follow=True)
        self.assertContains(response, "déjà publié")

        response = self.client.post(reverse("dashboard:results_unpublish"))
        self.assertRedirects(response, reverse("dashboard:schedule"), fetch_redirect_response=False)
        self.edition.refresh_from_db()
        self.assertFalse(self.edition.results_published)
        self.assertIsNone(self.edition.results_published_at)
        self.assertTrue(AuditLog.objects.filter(action="Palmarès dépublié").exists())

        results_page = self.client.get(reverse("awards:results"))
        self.assertFalse(results_page.context["published"])

        response = self.client.post(reverse("dashboard:results_unpublish"), follow=True)
        self.assertContains(response, "pas publié")

    def test_club_link_regeneration_invalidates_old_link(self):
        old = ClubInvite.objects.create(code="OLD-CLUB-CODE", label="Ancien lien")
        self.client.force_login(self.super_admin)
        response = self.client.post(reverse("dashboard:club_link_regenerate"))
        self.assertRedirects(response, reverse("dashboard:schedule"), fetch_redirect_response=False)
        old.refresh_from_db()
        self.assertFalse(old.is_active)
        new = ClubInvite.active()
        self.assertIsNotNone(new)
        self.assertNotEqual(new.code, old.code)
        self.assertEqual(new.created_by, self.super_admin)
        self.assertTrue(AuditLog.objects.filter(action="Lien club régénéré").exists())

        self.client.post(reverse("accounts:logout"))
        response = self.client.get(
            reverse("accounts:club_invite", kwargs={"code": old.code})
        )
        self.assertRedirects(response, reverse("awards:home"), fetch_redirect_response=False)
        self.assertNotIn("club_invite_code", self.client.session)

    def test_regenerate_link_requires_post(self):
        self.client.force_login(self.super_admin)
        self.assertEqual(self.client.get(reverse("dashboard:club_link_regenerate")).status_code, 405)


class ContentManagementTests(DashboardBase):
    def setUp(self):
        super().setUp()
        self.anime = Anime.objects.create(
            title="Frieren",
            slug="frieren",
            cover=make_gif("frieren.gif"),
            studio="MADHOUSE",
        )
        self.cat1_nominees = list(self.cat1.nominees.all())

    def test_organizer_creates_and_edits_category(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("dashboard:category_create"),
            {
                "name": "Meilleur Générique",
                "group": "moments",
                "description": "Le générique qu'on ne saute jamais.",
                "kanji": "音楽",
                "is_active": "on",
            },
        )
        created = Category.objects.get(name="Meilleur Générique")
        self.assertRedirects(
            response,
            reverse("dashboard:category_edit", kwargs={"pk": created.pk}),
            fetch_redirect_response=False,
        )
        self.assertEqual(created.slug, "meilleur-generique")
        self.assertEqual(created.order, 3)
        self.assertTrue(AuditLog.objects.filter(action="Catégorie créée").exists())

        response = self.client.post(
            reverse("dashboard:category_edit", kwargs={"pk": created.pk}),
            {
                "name": "Meilleur Générique",
                "group": "moments",
                "description": "Description mise à jour.",
                "kanji": "音楽",
            },
        )
        created.refresh_from_db()
        self.assertFalse(created.is_active)
        self.assertEqual(created.description, "Description mise à jour.")
        self.assertTrue(AuditLog.objects.filter(action="Catégorie désactivée").exists())

        response = self.client.post(
            reverse("dashboard:category_edit", kwargs={"pk": created.pk}),
            {
                "name": "Meilleur Générique",
                "group": "moments",
                "description": "Description mise à jour.",
                "kanji": "音楽",
                "is_active": "on",
            },
        )
        created.refresh_from_db()
        self.assertTrue(created.is_active)
        self.assertTrue(AuditLog.objects.filter(action="Catégorie activée").exists())

        # Duplicate name is rejected.
        response = self.client.post(
            reverse("dashboard:category_create"),
            {"name": self.cat1.name, "group": "works", "is_active": "on"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Category.objects.filter(name=self.cat1.name).count(), 1)

    def test_category_move_and_delete_rules(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("dashboard:category_move", kwargs={"pk": self.cat2.pk, "direction": "up"})
        )
        self.assertRedirects(response, reverse("dashboard:categories"), fetch_redirect_response=False)
        self.cat1.refresh_from_db()
        self.cat2.refresh_from_db()
        self.assertEqual(self.cat1.order, 2)
        self.assertEqual(self.cat2.order, 1)

        Vote.objects.create(
            voter=self.external, category=self.cat1, ranking=[self.cat1_nominees[0].pk]
        )
        response = self.client.post(
            reverse("dashboard:category_delete", kwargs={"pk": self.cat1.pk}), follow=True
        )
        self.assertTrue(Category.objects.filter(pk=self.cat1.pk).exists())
        self.assertContains(response, "Impossible de supprimer cette catégorie")

        temp = self.make_category("Catégorie Temporaire", "temporaire", order=3)
        response = self.client.post(
            reverse("dashboard:category_delete", kwargs={"pk": temp.pk})
        )
        self.assertRedirects(response, reverse("dashboard:categories"), fetch_redirect_response=False)
        self.assertFalse(Category.objects.filter(pk=temp.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="Catégorie supprimée").exists())

    def test_voter_cannot_manage_content(self):
        self.client.force_login(self.external)
        response = self.client.post(
            reverse("dashboard:category_create"),
            {"name": "Interdit", "group": "works"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Category.objects.filter(name="Interdit").exists())

    def test_nominee_create_validation_and_ordering(self):
        self.client.force_login(self.admin)
        url = reverse("dashboard:nominee_create", kwargs={"pk": self.cat1.pk})

        response = self.client.post(
            url,
            {"name": "Sans Image", "anime": "", "subtitle": "", "image": ""},
            follow=True,
        )
        self.assertContains(response, "Ajoute une image")
        self.assertFalse(Nominee.objects.filter(name="Sans Image").exists())

        response = self.client.post(
            url,
            {
                "name": "Avec Affiche",
                "anime": self.anime.pk,
                "subtitle": "Studio Test",
                "image": "",
            },
        )
        self.assertRedirects(
            response,
            reverse("dashboard:category_edit", kwargs={"pk": self.cat1.pk}),
            fetch_redirect_response=False,
        )
        nominee = Nominee.objects.get(category=self.cat1, name="Avec Affiche")
        self.assertEqual(nominee.order, 5)
        self.assertEqual(nominee.anime, self.anime)
        self.assertEqual(nominee.image_url, self.anime.cover.url)
        self.assertTrue(AuditLog.objects.filter(action="Nominé ajouté").exists())

        # Duplicate name (case-insensitive) is rejected.
        response = self.client.post(
            url,
            {"name": "avec affiche", "anime": self.anime.pk, "subtitle": "", "image": ""},
            follow=True,
        )
        self.assertContains(response, "existe déjà")
        self.assertEqual(Nominee.objects.filter(category=self.cat1, name__iexact="avec affiche").count(), 1)

        # Uploaded image works too.
        response = self.client.post(
            url,
            {
                "name": "Avec Fichier",
                "anime": "",
                "subtitle": "",
                "image": make_gif("nominee.gif"),
            },
        )
        self.assertEqual(response.status_code, 302)
        uploaded = Nominee.objects.get(category=self.cat1, name="Avec Fichier")
        self.assertTrue(uploaded.image)

        # Maximum 15 nominees per category is enforced.
        for index in range(15 - self.cat1.nominees.count()):
            Nominee.objects.create(category=self.cat1, name=f"Supplément {index}", order=10 + index)
        response = self.client.post(
            url,
            {"name": "Trop", "anime": self.anime.pk, "subtitle": "", "image": ""},
            follow=True,
        )
        self.assertContains(response, "maximum autorisé")
        self.assertFalse(Nominee.objects.filter(name="Trop").exists())

    def test_nominee_edit_move_and_delete_rules(self):
        self.client.force_login(self.admin)
        first = self.cat1_nominees[0]
        first.anime = self.anime
        first.save()
        response = self.client.post(
            reverse("dashboard:nominee_edit", kwargs={"pk": first.pk}),
            {
                "name": "Nom Modifié",
                "anime": self.anime.pk,
                "subtitle": "Précision",
                "image": "",
            },
        )
        self.assertRedirects(
            response,
            reverse("dashboard:category_edit", kwargs={"pk": self.cat1.pk}),
            fetch_redirect_response=False,
        )
        first.refresh_from_db()
        self.assertEqual(first.name, "Nom Modifié")
        self.assertEqual(first.subtitle, "Précision")
        self.assertTrue(AuditLog.objects.filter(action="Nominé modifié").exists())

        # Move third nominee up.
        third = self.cat1_nominees[2]
        self.client.post(
            reverse("dashboard:nominee_move", kwargs={"pk": third.pk, "direction": "up"})
        )
        third.refresh_from_db()
        self.assertEqual(third.order, 2)
        moved = self.cat1_nominees[1]
        moved.refresh_from_db()
        self.assertEqual(moved.order, 3)

        # An active category cannot drop below 4 nominees.
        response = self.client.post(
            reverse("dashboard:nominee_delete", kwargs={"pk": self.cat1_nominees[0].pk}), follow=True
        )
        self.assertContains(response, "au moins 4 nominés")
        self.assertEqual(self.cat1.nominees.count(), 4)

        # With 5 nominees, deletion is allowed...
        extra = Nominee.objects.create(category=self.cat1, name="Cinquième", order=5)
        response = self.client.post(
            reverse("dashboard:nominee_delete", kwargs={"pk": extra.pk})
        )
        self.assertRedirects(
            response,
            reverse("dashboard:category_edit", kwargs={"pk": self.cat1.pk}),
            fetch_redirect_response=False,
        )
        self.assertFalse(Nominee.objects.filter(pk=extra.pk).exists())

        # ...unless the nominee already received votes.
        voted = Nominee.objects.create(category=self.cat1, name="Voté", order=5)
        Vote.objects.create(voter=self.external, category=self.cat1, ranking=[voted.pk])
        response = self.client.post(
            reverse("dashboard:nominee_delete", kwargs={"pk": voted.pk}), follow=True
        )
        self.assertContains(response, "votes ont déjà été exprimés")
        self.assertTrue(Nominee.objects.filter(pk=voted.pk).exists())

        # Removing a nominee never breaks the 4-minimum when the category is inactive.
        self.cat1.is_active = False
        self.cat1.save(update_fields=["is_active"])
        fourth = self.cat1.nominees.filter(name__startswith="Nominé 4").first()
        response = self.client.post(
            reverse("dashboard:nominee_delete", kwargs={"pk": fourth.pk})
        )
        self.assertRedirects(
            response,
            reverse("dashboard:category_edit", kwargs={"pk": self.cat1.pk}),
            fetch_redirect_response=False,
        )
        self.assertFalse(Nominee.objects.filter(pk=fourth.pk).exists())

    def test_anime_library_crud_and_constraints(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("dashboard:anime_create"),
            {
                "title": "Dandadan",
                "original_title": "ダンダダン",
                "year": 2024,
                "studio": "Science SARU",
                "genres": "Action, Comédie",
                "synopsis": "Une chasse aux esprits haute en couleur.",
                "cover": make_gif("dandadan.gif"),
            },
        )
        self.assertRedirects(response, reverse("dashboard:animes"), fetch_redirect_response=False)
        anime = Anime.objects.get(title="Dandadan")
        self.assertEqual(anime.slug, "dandadan")
        self.assertTrue(anime.cover)
        self.assertTrue(AuditLog.objects.filter(action="Anime ajouté").exists())

        response = self.client.get(reverse("dashboard:animes") + "?q=Dandadan")
        self.assertEqual([a.pk for a in response.context["animes"]], [anime.pk])
        self.assertEqual(response.context["total_animes"], 2)

        response = self.client.post(
            reverse("dashboard:anime_edit", kwargs={"pk": anime.pk}),
            {
                "title": "Dandadan Saison 2",
                "original_title": "ダンダダン",
                "year": 2025,
                "studio": "Science SARU",
                "genres": "Action, Comédie",
                "synopsis": "Suite.",
                "cover": make_gif("dandadan2.gif"),
            },
        )
        self.assertRedirects(response, reverse("dashboard:animes"), fetch_redirect_response=False)
        anime.refresh_from_db()
        self.assertEqual(anime.title, "Dandadan Saison 2")
        self.assertTrue(AuditLog.objects.filter(action="Anime modifié").exists())

        # Cannot delete an anime linked to a nominee.
        self.cat1_nominees[0].anime = anime
        self.cat1_nominees[0].save()
        response = self.client.post(
            reverse("dashboard:anime_delete", kwargs={"pk": anime.pk}), follow=True
        )
        self.assertTrue(Anime.objects.filter(pk=anime.pk).exists())
        self.assertContains(response, "Impossible de supprimer cet anime")

        # Unlinked anime can be deleted.
        free = Anime.objects.create(title="Solo Leveling", slug="solo", cover=make_gif("solo.gif"))
        response = self.client.post(reverse("dashboard:anime_delete", kwargs={"pk": free.pk}))
        self.assertRedirects(response, reverse("dashboard:animes"), fetch_redirect_response=False)
        self.assertFalse(Anime.objects.filter(pk=free.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="Anime supprimé").exists())

    def test_journal_and_participation_pages_render_and_log_actions(self):
        Vote.objects.create(
            voter=self.external, category=self.cat1, ranking=[self.cat1_nominees[0].pk]
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("dashboard:participation"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stats"]["total_votes"], 1)
        self.assertEqual(response.context["hour_peak"], 1)

        response = self.client.get(reverse("dashboard:journal"))
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.context["page_obj"].paginator.count, 0)

        self.client.post(
            reverse("dashboard:category_create"),
            {"name": "Journal Test", "group": "works", "is_active": "on"},
        )
        response = self.client.get(reverse("dashboard:journal"))
        self.assertContains(response, "Catégorie créée")
