from django.contrib.auth import authenticate, get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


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
