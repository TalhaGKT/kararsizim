from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse, reverse_lazy
from django.utils import timezone

from .forms import RESERVED_USERNAMES, SignupForm
from .models import RateLimitHit
from .ratelimit import LIMIT_MESSAGE, LIMITS, client_network, is_limited, record_hit

User = get_user_model()
PASSWORD = "cok-gizli-parola-1"


class UserModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="Deneme_1", email="Deneme@Example.com", password="cok-gizli-parola-1"
        )

    def test_email_and_username_are_stored_lowercase(self):
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "deneme@example.com")
        self.assertEqual(self.user.username, "deneme_1")

    def test_uniqueness_ignores_case(self):
        for username, email in (("DENEME_1", "baska@example.com"), ("baska", "DENEME@example.com")):
            with self.subTest(username=username, email=email):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    User.objects.create_user(username=username, email=email, password="x")

    def test_login_uses_email(self):
        self.assertEqual(
            authenticate(username="deneme@example.com", password="cok-gizli-parola-1"), self.user
        )
        self.assertIsNone(authenticate(username="deneme_1", password="cok-gizli-parola-1"))

    def test_invalid_usernames_are_rejected(self):
        for username in ("ab", "a" * 21, "çiçek", "iki kelime", "nokta.li", "satir\n"):
            with self.subTest(username=username), self.assertRaises(ValidationError):
                User(username=username, email="yeni@example.com", password="x").full_clean()


class UserAdminTests(TestCase):
    def test_admin_can_add_user(self):
        self.client.force_login(
            User.objects.create_superuser(
                username="yonetici", email="yonetici@example.com", password="x"
            )
        )
        response = self.client.post(
            reverse("admin:accounts_user_add"),
            {
                "username": "yeni_uye",
                "email": "yeni@example.com",
                "usable_password": "true",
                "password1": "cok-gizli-parola-1",
                "password2": "cok-gizli-parola-1",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(User.objects.filter(email="yeni@example.com").exists())

    def test_admin_cannot_delete_own_account_but_can_delete_others(self):
        me = User.objects.create_superuser(username="ben", email="ben@example.com", password="x")
        other = User.objects.create_user(username="diger", email="d@example.com", password="x")
        self.client.force_login(me)

        def delete(user):
            url = reverse("admin:accounts_user_delete", args=[user.pk])
            return self.client.post(url, {"post": "yes"})

        self.assertEqual(delete(me).status_code, 403)
        # Toplu silmede kendisi de seçiliyse hiçbir hesap silinmez.
        self.client.post(
            reverse("admin:accounts_user_changelist"),
            {"action": "delete_selected", "_selected_action": [me.pk, other.pk], "post": "yes"},
        )
        self.assertEqual(User.objects.filter(pk__in=[me.pk, other.pk]).count(), 2)

        self.assertEqual(delete(other).status_code, 302)
        self.assertFalse(User.objects.filter(pk=other.pk).exists())


def signup_data(**overrides):
    return {
        "username": "yeni_uye",
        "email": "yeni@example.com",
        "password1": PASSWORD,
        "password2": PASSWORD,
        **overrides,
    }


class SignupTests(TestCase):
    url = reverse_lazy("accounts:signup")

    def assert_rejected(self, field, message, **overrides):
        count = User.objects.count()
        response = self.client.post(self.url, signup_data(**overrides))
        self.assertEqual(response.status_code, 200)
        self.assertIn(message, " ".join(response.context["form"].errors.get(field, [])))
        self.assertEqual(User.objects.count(), count)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(
            self.url, signup_data(username="Yeni_Uye", email="Yeni@Example.com")
        )
        self.assertRedirects(response, reverse("polls:home"))
        user = User.objects.get()
        self.assertEqual((user.username, user.email), ("yeni_uye", "yeni@example.com"))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
        self.assertTrue(user.check_password(PASSWORD))
        self.assertFalse(user.is_staff)

    def test_duplicates_are_rejected_ignoring_case(self):
        User.objects.create_user(username="yeni_uye", email="yeni@example.com", password=PASSWORD)
        self.assert_rejected(
            "username", "Bu kullanıcı adı alınmış.", username="YENI_UYE", email="baska@example.com"
        )
        self.assert_rejected(
            "email", "Bu e-posta adresi zaten kayıtlı.", username="baska", email="YENI@EXAMPLE.COM"
        )

    def test_reserved_usernames_are_rejected(self):
        for username in sorted(RESERVED_USERNAMES) + ["Admin"]:
            with self.subTest(username=username):
                self.assert_rejected(
                    "username", "Bu kullanıcı adı kullanılamaz.", username=username
                )

    def test_invalid_usernames_are_rejected(self):
        for username in ("ab", "çiçek", "iki kelime"):
            with self.subTest(username=username):
                self.assert_rejected("username", "3-20 karakter", username=username)

    def test_invalid_passwords_are_rejected(self):
        self.assert_rejected("password2", "", password2="farkli-parola-1")
        for password in ("Kx9!a", "password", "82649173"):
            with self.subTest(password=password):
                form = SignupForm(signup_data(password1=password, password2=password))
                self.assertFalse(form.is_valid())

    def test_race_shows_error_instead_of_crashing(self):
        with patch.object(SignupForm, "save", side_effect=IntegrityError):
            response = self.client.post(self.url, signup_data())
        self.assertContains(response, "az önce kaydedildi")

    def test_next_is_followed_only_within_site(self):
        for target, expected in (("/yonetim/", "/yonetim/"), ("https://kotu.example/", "/")):
            with self.subTest(target=target):
                User.objects.all().delete()
                self.client.logout()
                response = self.client.post(self.url, signup_data(next=target))
                self.assertRedirects(response, expected, fetch_redirect_response=False)


class LoginLogoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="uye", email="uye@example.com", password=PASSWORD
        )

    def login(self, email="uye@example.com", password=PASSWORD, **extra):
        return self.client.post(
            reverse("accounts:login"), {"username": email, "password": password, **extra}
        )

    def test_login_ignores_email_case(self):
        self.assertRedirects(self.login(email="UYE@Example.com"), reverse("polls:home"))
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))

    def test_wrong_email_and_wrong_password_look_the_same(self):
        for data in ({"email": "yok@example.com"}, {"password": "yanlis"}):
            with self.subTest(**data):
                response = self.login(**data)
                self.assertContains(response, "E-posta veya parola hatalı.")
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_follows_next_only_within_site(self):
        self.assertRedirects(
            self.login(next="/yonetim/"), "/yonetim/", fetch_redirect_response=False
        )
        self.client.logout()
        self.assertRedirects(self.login(next="https://kotu.example/"), "/")

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.client.post(reverse("accounts:logout")), reverse("polls:home"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_forms_require_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        for name in ("signup", "login", "logout"):
            with self.subTest(name=name):
                self.assertEqual(client.post(reverse(f"accounts:{name}")).status_code, 403)

    def test_members_are_redirected_from_signup_and_login(self):
        self.client.force_login(self.user)
        for name in ("signup", "login"):
            with self.subTest(name=name):
                self.assertRedirects(
                    self.client.get(reverse(f"accounts:{name}")), reverse("polls:home")
                )

    def test_menu_shows_username_but_never_email(self):
        response = self.client.get(reverse("polls:home"))
        self.assertContains(response, reverse("accounts:signup"))
        self.assertNotContains(response, reverse("accounts:logout"))

        self.client.force_login(self.user)
        response = self.client.get(reverse("polls:home"))
        self.assertContains(response, "@uye")
        self.assertContains(response, reverse("accounts:logout"))
        self.assertNotContains(response, reverse("accounts:signup"))
        self.assertNotContains(response, self.user.email)


class RateLimitTests(TestCase):
    def request(self, address="203.0.113.5"):
        return RequestFactory().get("/", REMOTE_ADDR=address)

    def hit(self, action, count, request=None):
        for _ in range(count):
            record_hit(request or self.request(), action)

    def test_limit_applies_per_address_and_action(self):
        self.hit("vote", 59)
        self.assertFalse(is_limited(self.request(), "vote"))
        self.hit("vote", 1)
        self.assertTrue(is_limited(self.request(), "vote"))
        self.assertFalse(is_limited(self.request("203.0.113.6"), "vote"))
        self.assertFalse(is_limited(self.request(), "login"))

    def test_limit_ends_after_window(self):
        self.hit("vote", 60)
        RateLimitHit.objects.update(created_at=timezone.now() - timedelta(minutes=11))
        self.assertFalse(is_limited(self.request(), "vote"))

    def test_address_is_not_stored_and_old_hits_are_deleted(self):
        self.hit("vote", 1)
        self.assertNotIn("203.0.113.5", RateLimitHit.objects.get().key)
        RateLimitHit.objects.update(created_at=timezone.now() - timedelta(days=1, minutes=1))
        self.hit("vote", 1)
        self.assertEqual(RateLimitHit.objects.count(), 1)

    def test_ipv6_neighbours_share_a_limit(self):
        first, second, other = (
            client_network(self.request(address))
            for address in ("2001:db8:1:1::1", "2001:db8:1:1:ffff::2", "2001:db8:1:2::1")
        )
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)

    @override_settings(CLIENT_IP_HEADER="HTTP_X_REAL_IP")
    def test_production_reads_address_from_vercel_header(self):
        request = RequestFactory().get("/", REMOTE_ADDR="10.0.0.1", HTTP_X_REAL_IP="203.0.113.9")
        self.assertEqual(client_network(request), "203.0.113.9")

    def test_failed_logins_block_both_login_pages(self):
        user = User.objects.create_superuser(
            username="yetkili", email="yetkili@example.com", password=PASSWORD
        )
        pages = (reverse("accounts:login"), reverse("admin:login"))
        good = {"username": user.email, "password": PASSWORD}
        for i in range(LIMITS["login"][0]):
            response = self.client.post(pages[i % 2], {**good, "password": "yanlis"})
            self.assertNotContains(response, LIMIT_MESSAGE)
        for page in pages:
            with self.subTest(page=page):
                self.assertContains(self.client.post(page, good), LIMIT_MESSAGE)
        RateLimitHit.objects.all().delete()
        self.assertEqual(self.client.post(pages[0], good).status_code, 302)
        self.assertFalse(RateLimitHit.objects.exists())  # doğru giriş sayılmaz

    def test_signup_limit(self):
        limit = LIMITS["signup"][0]
        for i in range(limit + 1):
            response = Client().post(
                reverse("accounts:signup"),
                {
                    "username": f"yeni_{i}",
                    "email": f"yeni_{i}@example.com",
                    "password1": PASSWORD,
                    "password2": PASSWORD,
                },
            )
        self.assertContains(response, LIMIT_MESSAGE)
        self.assertEqual(User.objects.count(), limit)


class PrivacyPageTests(TestCase):
    def test_page_is_public_and_linked(self):
        url = reverse("privacy")
        self.assertContains(self.client.get(url), "Gizlilik ve aydınlatma metni")
        self.assertContains(self.client.get(reverse("polls:home")), f'href="{url}"')
        # Kayıt sayfasında iki bağlantı olur: formda ve sayfa altında.
        self.assertContains(self.client.get(reverse("accounts:signup")), f'href="{url}"', count=2)
