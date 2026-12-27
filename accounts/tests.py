from unittest.mock import patch

from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse, reverse_lazy

from .forms import RESERVED_USERNAMES, SignupForm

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
