from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlparse

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import ClubInvite, User


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class UserModelTests(TestCase):
    def test_role_flags_stay_synced(self):
        voter = User.objects.create_user(email="Voter@Example.com", password="MotDePasse2026!")
        self.assertEqual(voter.email, "voter@example.com")
        self.assertEqual(voter.role, User.Role.VOTER)
        self.assertFalse(voter.is_staff)
        self.assertFalse(voter.is_superuser)
        self.assertTrue(voter.is_voter)

        admin = User.objects.create_user(
            email="admin@example.com", password="MotDePasse2026!", role=User.Role.ADMIN
        )
        self.assertTrue(admin.is_staff)
        self.assertFalse(admin.is_superuser)

        super_admin = User.objects.create_superuser(email="super@example.com", password="MotDePasse2026!")
        self.assertEqual(super_admin.role, User.Role.SUPER_ADMIN)
        self.assertTrue(super_admin.is_staff)
        self.assertTrue(super_admin.is_superuser)

        # Changing the business role through save() realigns Django flags.
        voter.role = User.Role.ADMIN
        voter.save()
        self.assertTrue(voter.is_staff)
        self.assertFalse(voter.is_superuser)

    def test_profile_helpers(self):
        user = User.objects.create_user(
            email="awa.diop@example.com",
            display_name="Awa Diop",
            is_internal=True,
        )
        self.assertEqual(user.initials, "AD")
        self.assertEqual(user.short_name, "Awa")
        self.assertEqual(user.profile_label, "Interne")
        self.assertFalse(hasattr(user, "weight_label"))

        external = User.objects.create_user(email="kossi@example.com", display_name="Kossi Mensah")
        self.assertEqual(external.profile_label, "Externe")
        self.assertFalse(hasattr(external, "weight_label"))

        admin = User.objects.create_user(
            email="orga@example.com", display_name="Orga", role=User.Role.ADMIN
        )
        self.assertEqual(admin.profile_label, "Admin")
        self.assertFalse(admin.is_voter)
        self.assertTrue(admin.is_admin_role)

    def test_blocked_role_helpers(self):
        admin = User.objects.create_user(
            email="orga@example.com", password="MotDePasse2026!", role=User.Role.ADMIN
        )
        admin.is_blocked = True
        admin.save(update_fields=["is_blocked"])
        self.assertFalse(admin.is_admin_role)
        self.assertFalse(admin.is_super_admin_role)


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    GOOGLE_ENABLED=False,
    DEMO_AUTH=True,
)
class ClubInviteTests(TestCase):
    def setUp(self):
        self.invite = ClubInvite.objects.create(code="CLUB-TEST-2026", label="Lien de test")
        self.external = User.objects.create_user(
            email="externe@example.com",
            password="MotDePasse2026!",
            display_name="Externe Test",
            is_internal=False,
        )
        self.internal = User.objects.create_user(
            email="interne@example.com",
            password="MotDePasse2026!",
            display_name="Interne Test",
            is_internal=True,
        )
        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="MotDePasse2026!",
            display_name="Admin Test",
            role=User.Role.ADMIN,
        )

    def invite_url(self, code="CLUB-TEST-2026"):
        return reverse("accounts:club_invite", kwargs={"code": code})

    def test_anonymous_link_then_login_promotes_to_internal(self):
        response = self.client.get(self.invite_url())
        self.assertRedirects(
            response,
            reverse("accounts:voter_login") + "?" + urlencode({"next": reverse("awards:ballot")}),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.session.get("club_invite_code"), self.invite.code)

        response = self.client.post(
            reverse("accounts:demo_login"),
            {"email": self.external.email, "next": reverse("awards:ballot")},
        )
        self.assertRedirects(response, reverse("awards:ballot"), fetch_redirect_response=False)
        self.external.refresh_from_db()
        self.assertTrue(self.external.is_internal)
        self.assertNotIn("club_invite_code", self.client.session)

    def test_logged_in_external_is_promoted_immediately(self):
        self.client.force_login(self.external)
        response = self.client.get(self.invite_url(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.external.refresh_from_db()
        self.assertTrue(self.external.is_internal)
        html = response.content.decode()
        for forbidden in ["60 %", "40 %", "65 %", "35 %", "pèse", "pèsera"]:
            self.assertNotIn(forbidden, html)

    def test_logged_in_internal_stays_internal(self):
        self.client.force_login(self.internal)
        response = self.client.get(self.invite_url())
        self.assertRedirects(response, reverse("awards:ballot"), fetch_redirect_response=False)
        self.internal.refresh_from_db()
        self.assertTrue(self.internal.is_internal)

    def test_admin_visiting_link_stays_on_public_home_without_admin_link(self):
        self.client.force_login(self.admin)
        response = self.client.get(self.invite_url(), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.redirect_chain[-1][0], reverse("awards:home"))
        self.assertNotContains(response, reverse("dashboard:overview"))
        self.assertNotContains(response, reverse("dashboard:login"))
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_internal)

    def test_code_entry_before_login_promotes_new_account(self):
        login_url = reverse("accounts:voter_login")
        response = self.client.get(login_url)
        self.assertContains(response, reverse("accounts:club_code"))
        self.assertContains(response, 'name="code"')

        response = self.client.post(
            reverse("accounts:club_code"),
            {"code": self.invite.code, "next": reverse("awards:ballot")},
        )
        self.assertRedirects(
            response,
            login_url + "?" + urlencode({"next": reverse("awards:ballot")}),
            fetch_redirect_response=False,
        )
        self.assertEqual(self.client.session.get("club_invite_code"), self.invite.code)

        response = self.client.post(
            reverse("accounts:demo_login"),
            {"email": "membre.code@example.com", "display_name": "Membre Code"},
        )
        self.assertRedirects(response, reverse("awards:ballot"), fetch_redirect_response=False)
        created = User.objects.get(email="membre.code@example.com")
        self.assertTrue(created.is_internal)
        self.assertEqual(created.role, User.Role.VOTER)

    def test_code_entry_accepts_full_club_link(self):
        full_link = f"https://sira.pythonanywhere.com{self.invite_url()}"
        response = self.client.post(
            reverse("accounts:club_code"),
            {"code": full_link, "next": reverse("awards:ballot")},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session.get("club_invite_code"), self.invite.code)

    def test_logged_in_external_enters_code_from_ballot_page(self):
        self.client.force_login(self.external)
        response = self.client.get(reverse("awards:ballot"))
        self.assertContains(response, reverse("accounts:club_code"))
        self.assertContains(response, "votant·e interne")

        response = self.client.post(
            reverse("accounts:club_code"),
            {"code": self.invite.code, "next": reverse("awards:ballot")},
        )
        self.assertRedirects(response, reverse("awards:ballot"), fetch_redirect_response=False)
        self.external.refresh_from_db()
        self.assertTrue(self.external.is_internal)
        self.assertNotIn("club_invite_code", self.client.session)

    def test_invalid_code_is_rejected_publicly(self):
        response = self.client.post(
            reverse("accounts:club_code"),
            {"code": "MAUVAIS-CODE", "next": reverse("awards:ballot")},
        )
        self.assertRedirects(
            response,
            reverse("accounts:voter_login") + "?" + urlencode({"next": reverse("awards:ballot")}),
            fetch_redirect_response=False,
        )
        self.assertNotIn("club_invite_code", self.client.session)

        self.client.force_login(self.external)
        response = self.client.post(
            reverse("accounts:club_code"), {"code": "MAUVAIS-CODE"}
        )
        self.assertRedirects(response, reverse("awards:ballot"), fetch_redirect_response=False)
        self.external.refresh_from_db()
        self.assertFalse(self.external.is_internal)

    def test_admin_code_entry_redirects_to_public_home(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("accounts:club_code"), {"code": self.invite.code}
        )
        self.assertRedirects(response, reverse("awards:home"), fetch_redirect_response=False)
        self.admin.refresh_from_db()
        self.assertFalse(self.admin.is_internal)

    def test_code_entry_requires_post(self):
        response = self.client.get(reverse("accounts:club_code"))
        self.assertEqual(response.status_code, 405)

    def test_invalid_or_inactive_link_is_rejected(self):
        response = self.client.get(self.invite_url("UNKNOWN-CODE"))
        self.assertRedirects(response, reverse("awards:home"), fetch_redirect_response=False)
        self.assertNotIn("club_invite_code", self.client.session)

        self.invite.is_active = False
        self.invite.save(update_fields=["is_active"])
        response = self.client.get(self.invite_url())
        self.assertRedirects(response, reverse("awards:home"), fetch_redirect_response=False)
        self.assertNotIn("club_invite_code", self.client.session)

    def test_link_promotes_new_account_created_through_demo_login(self):
        response = self.client.get(self.invite_url())
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            reverse("accounts:demo_login"),
            {"email": "nouveau@example.com", "display_name": "Nouveau Membre"},
        )
        self.assertRedirects(response, reverse("awards:ballot"), fetch_redirect_response=False)
        user = User.objects.get(email="nouveau@example.com")
        self.assertTrue(user.is_internal)
        self.assertEqual(user.role, User.Role.VOTER)

    def test_club_invite_messages_do_not_mention_weighting(self):
        self.client.force_login(self.external)
        response = self.client.get(self.invite_url(), follow=True)
        html = response.content.decode()
        for forbidden in ["60 %", "40 %", "65 %", "35 %", "pèse", "pèsera", "poids"]:
            self.assertNotIn(forbidden, html)


@override_settings(
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    GOOGLE_ENABLED=False,
    DEMO_AUTH=True,
)
class VoterAuthTests(TestCase):
    def setUp(self):
        self.voter = User.objects.create_user(
            email="awa.diop@demo.otaku.esgis",
            display_name="Awa Diop",
            is_internal=False,
        )
        self.admin = User.objects.create_user(
            email="admin@example.com",
            password="MotDePasse2026!",
            display_name="Admin",
            role=User.Role.ADMIN,
        )

    def test_allauth_signup_page_renders_without_username_field(self):
        response = self.client.get("/accounts/signup/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="email"')
        self.assertNotContains(response, 'name="username"')

    def test_social_signup_form_works_with_email_only_user(self):
        from allauth.socialaccount.forms import SignupForm
        from allauth.socialaccount.models import SocialLogin

        form = SignupForm(sociallogin=SocialLogin(user=User(email="nouveau@example.com")))
        self.assertEqual(list(form.fields), ["email"])

    @override_settings(
        GOOGLE_ENABLED=True,
        DEMO_AUTH=False,
        SOCIALACCOUNT_PROVIDERS={
            "google": {
                "APP": {"client_id": "test-client-id", "secret": "test-secret", "key": ""},
                "SCOPE": ["profile", "email"],
                "AUTH_PARAMS": {"access_type": "online"},
                "OAUTH_PKCE_ENABLED": True,
            }
        },
    )
    def test_google_callback_creates_and_logs_in_new_voter(self):
        start = self.client.get(reverse("accounts:voter_login"))
        login_url = start.context["start_href"]
        self.assertTrue(login_url.startswith("/accounts/google/login/"))
        start = self.client.get(login_url)
        location = start["Location"]
        query = parse_qs(urlparse(location).query)
        state = query["state"][0]
        self.assertEqual(query["redirect_uri"][0], "http://testserver/accounts/google/login/callback/")

        userinfo = {
            "id": "google-sub-123",
            "email": "nouveau.votant@example.com",
            "verified_email": True,
            "name": "Nouveau Votant",
            "given_name": "Nouveau",
            "family_name": "Votant",
            "picture": "https://example.com/avatar.png",
        }
        with (
            patch(
                "allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token",
                return_value={"access_token": "fake-token"},
            ),
            patch(
                "allauth.socialaccount.providers.google.views.GoogleOAuth2Adapter._fetch_user_info",
                return_value=userinfo,
            ),
        ):
            callback = self.client.get(
                reverse("google_callback"),
                {"state": state, "code": "fake-code", "iss": "https://accounts.google.com"},
            )

        self.assertRedirects(callback, reverse("awards:ballot"), fetch_redirect_response=False)
        voter = User.objects.get(email="nouveau.votant@example.com")
        self.assertEqual(voter.role, User.Role.VOTER)
        self.assertEqual(voter.display_name, "Nouveau Votant")
        self.assertEqual(voter.socialaccount_set.get(provider="google").uid, "google-sub-123")
        self.assertEqual(int(self.client.session["_auth_user_id"]), voter.pk)

    @override_settings(
        GOOGLE_ENABLED=True,
        DEMO_AUTH=False,
        SOCIALACCOUNT_PROVIDERS={
            "google": {
                "APP": {"client_id": "test-client-id", "secret": "test-secret", "key": ""},
                "SCOPE": ["profile", "email"],
                "AUTH_PARAMS": {"access_type": "online"},
                "OAUTH_PKCE_ENABLED": True,
            }
        },
    )
    def test_google_callback_with_id_token_creates_and_logs_in_new_voter(self):
        """Reproduit la réponse réelle de Google, qui contient un id_token.

        Sans PyJWT (installé par django-allauth[socialaccount]), allauth lève
        ModuleNotFoundError au décodage de l'id_token, ce qui provoquait un 500
        après consommation du state.
        """
        import jwt

        start = self.client.get(reverse("accounts:voter_login"))
        login_url = start.context["start_href"]
        start = self.client.get(login_url)
        location = start["Location"]
        state = parse_qs(urlparse(location).query)["state"][0]

        id_token = jwt.encode(
            {
                "iss": "https://accounts.google.com",
                "aud": "test-client-id",
                "sub": "google-sub-idtoken-456",
                "email": "votant.idtoken@example.com",
                "email_verified": True,
                "name": "Votant IdToken",
                "given_name": "Votant",
                "family_name": "IdToken",
                "picture": "https://example.com/idtoken-avatar.png",
                "exp": 4102444800,
            },
            "unused-test-signing-key-at-least-32-bytes",
            algorithm="HS256",
        )
        with (
            patch(
                "allauth.socialaccount.providers.oauth2.client.OAuth2Client.get_access_token",
                return_value={"access_token": "fake-token", "id_token": id_token},
            ),
            patch(
                "allauth.socialaccount.providers.google.views.GoogleOAuth2Adapter._fetch_user_info",
                side_effect=AssertionError("id_token should avoid the userinfo call"),
            ),
        ):
            callback = self.client.get(
                reverse("google_callback"),
                {"state": state, "code": "fake-code", "iss": "https://accounts.google.com"},
            )

        self.assertRedirects(callback, reverse("awards:ballot"), fetch_redirect_response=False)
        voter = User.objects.get(email="votant.idtoken@example.com")
        self.assertEqual(voter.role, User.Role.VOTER)
        self.assertEqual(voter.display_name, "Votant IdToken")
        self.assertEqual(voter.avatar_url, "https://example.com/idtoken-avatar.png")
        self.assertEqual(voter.socialaccount_set.get(provider="google").uid, "google-sub-idtoken-456")
        self.assertEqual(int(self.client.session["_auth_user_id"]), voter.pk)

    @override_settings(
        GOOGLE_ENABLED=True,
        DEMO_AUTH=False,
        SOCIALACCOUNT_PROVIDERS={
            "google": {
                "APP": {"client_id": "test-client-id", "secret": "test-secret", "key": ""},
                "SCOPE": ["profile", "email"],
                "AUTH_PARAMS": {"access_type": "online"},
                "OAUTH_PKCE_ENABLED": True,
            }
        },
    )
    def test_google_login_start_uses_dedicated_cookie_and_no_store(self):
        response = self.client.get(reverse("google_login"), {"process": "login"})
        self.assertEqual(response.status_code, 302)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("otaku_sessionid", response.cookies)
        self.assertNotIn("sessionid", response.cookies)

    @override_settings(
        GOOGLE_ENABLED=True,
        DEMO_AUTH=False,
        SOCIALACCOUNT_PROVIDERS={
            "google": {
                "APP": {"client_id": "test-client-id", "secret": "test-secret", "key": ""},
                "SCOPE": ["profile", "email"],
                "AUTH_PARAMS": {"access_type": "online"},
                "OAUTH_PKCE_ENABLED": True,
            }
        },
    )
    def test_google_callback_without_state_logs_session_diagnostics(self):
        with self.assertLogs("accounts.adapters", level="WARNING") as captured:
            response = self.client.get(
                reverse("google_callback"),
                {"state": "unknown-state", "code": "fake-code"},
            )
        self.assertEqual(response.status_code, 401)
        log_line = "\n".join(captured.output)
        self.assertIn("state_known=False", log_line)
        self.assertIn("session_cookie_present=False", log_line)
        self.assertIn("has_code=True", log_line)

    def test_login_page_links_to_demo_chooser_when_google_is_absent(self):
        response = self.client.get(reverse("accounts:voter_login") + "?next=/categories/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("accounts:demo_login"))
        self.assertEqual(response.context["next"], "/categories/")

    @override_settings(GOOGLE_ENABLED=True, DEMO_AUTH=False)
    def test_login_page_links_to_google_when_configured(self):
        response = self.client.get(reverse("accounts:voter_login"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("/accounts/google/login/", response.context["start_href"])

    @override_settings(GOOGLE_ENABLED=False, DEMO_AUTH=False)
    def test_login_page_warns_when_no_sign_in_method_is_configured(self):
        response = self.client.get(reverse("accounts:voter_login"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["start_href"], "")
        self.assertContains(response, "Connexion indisponible")
        self.assertNotContains(response, reverse("accounts:demo_login"))

    def test_authenticated_voter_visiting_login_goes_to_next(self):
        self.client.force_login(self.voter)
        response = self.client.get(reverse("accounts:voter_login") + "?next=/categories/")
        self.assertRedirects(response, "/categories/", fetch_redirect_response=False)

    def test_authenticated_admin_visiting_voter_login_stays_public(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("accounts:voter_login"))
        self.assertRedirects(response, reverse("awards:home"), fetch_redirect_response=False)

    def test_demo_login_requires_valid_email(self):
        response = self.client.post(reverse("accounts:demo_login"), {"email": "pas-un-email"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "adresse e-mail valide")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_demo_login_refuses_admin_accounts(self):
        response = self.client.post(
            reverse("accounts:demo_login"),
            {"email": self.admin.email, "next": reverse("awards:ballot")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "compte organisateur")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_demo_login_refuses_blocked_voters(self):
        self.voter.is_blocked = True
        self.voter.save(update_fields=["is_blocked"])
        response = self.client.post(reverse("accounts:demo_login"), {"email": self.voter.email})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "compte est bloqué")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_demo_login_creates_external_voter_by_default(self):
        response = self.client.post(
            reverse("accounts:demo_login"),
            {
                "email": "invite@example.com",
                "display_name": "Invité Public",
                "next": reverse("awards:ballot"),
            },
        )
        self.assertRedirects(response, reverse("awards:ballot"), fetch_redirect_response=False)
        user = User.objects.get(email="invite@example.com")
        self.assertEqual(user.role, User.Role.VOTER)
        self.assertFalse(user.is_internal)
        self.assertEqual(user.display_name, "Invité Public")

    def test_demo_login_blocks_open_redirects(self):
        response = self.client.post(
            reverse("accounts:demo_login"),
            {"email": self.voter.email, "next": "https://evil.example/phish"},
        )
        self.assertRedirects(response, reverse("awards:ballot"), fetch_redirect_response=False)

    @override_settings(DEMO_AUTH=False)
    def test_demo_chooser_disabled_when_demo_auth_off(self):
        response = self.client.get(reverse("accounts:demo_login"))
        self.assertEqual(response.status_code, 404)

    @override_settings(GOOGLE_ENABLED=True, DEMO_AUTH=True)
    def test_demo_chooser_disabled_when_google_enabled(self):
        response = self.client.get(reverse("accounts:demo_login"))
        self.assertEqual(response.status_code, 404)

    def test_logout_requires_post(self):
        self.client.force_login(self.voter)
        response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("awards:home"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_blocked_voter_is_logged_out_by_middleware(self):
        self.client.force_login(self.voter)
        self.voter.is_blocked = True
        self.voter.save(update_fields=["is_blocked"])
        response = self.client.get(reverse("awards:home"), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertContains(response, "compte a été bloqué")

    def test_generate_invite_code_is_random(self):
        first = ClubInvite.objects.create()
        second = ClubInvite.objects.create()
        self.assertNotEqual(first.code, second.code)
        self.assertGreaterEqual(len(first.code), 20)
