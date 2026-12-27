from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse, reverse_lazy
from django.utils import timezone

from .models import Option, Poll

User = get_user_model()


def create_user(username="uye", **extra):
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password="x", **extra
    )


def create_poll(author, question="Bugün ne yapsam?", options=("Sinema", "Restoran"), **extra):
    poll = Poll.objects.create(author=author, question=question, **extra)
    for position, text in enumerate(options, start=1):
        Option.objects.create(poll=poll, text=text, position=position)
    return poll


class HomePageTests(TestCase):
    url = reverse_lazy("polls:home")

    def test_empty_state(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Kararsızım")
        self.assertContains(response, "css/style.css")
        self.assertContains(response, "Henüz anket yok. İlk kararsız sen ol!")

    def test_card_shows_poll_but_not_email(self):
        user = create_user()
        poll = create_poll(user)
        response = self.client.get(self.url)
        for text in (poll.question, "Sinema", "Restoran", "@uye", "<time", poll.get_absolute_url()):
            self.assertContains(response, text)
        self.assertNotContains(response, user.email)
        self.assertNotContains(response, "Henüz anket yok")

    def test_newest_first_ten_per_page(self):
        user = create_user()
        now = timezone.now()
        polls = [create_poll(user, f"Soru numara {i}") for i in range(12)]
        for age, poll in enumerate(polls):
            Poll.objects.filter(pk=poll.pk).update(created_at=now - timedelta(hours=age))
        self.assertEqual(list(self.client.get(self.url).context["page"]), polls[:10])
        self.assertEqual(
            list(self.client.get(self.url, {"sayfa": 2}).context["page"]), polls[10:]
        )
        for bad_page in ("abc", "999", "-1"):
            with self.subTest(page=bad_page):
                self.assertEqual(
                    self.client.get(self.url, {"sayfa": bad_page}).status_code, 200
                )

    def test_query_count_does_not_grow_with_polls(self):
        for i in range(5):
            create_poll(create_user(f"uye_{i}"))
        with self.assertNumQueries(3):  # sayım, anket + kullanıcı, seçenekler
            self.client.get(self.url)

    def test_user_input_is_escaped(self):
        create_poll(create_user(), "<script>alert(1)</script>", ("<b>a</b>", "b"))
        response = self.client.get(self.url)
        self.assertNotContains(response, "<script>alert(1)")
        self.assertNotContains(response, "<b>a</b>")


class PollDetailTests(TestCase):
    def test_visible_to_everyone(self):
        response = self.client.get(create_poll(create_user()).get_absolute_url())
        self.assertContains(response, "Bugün ne yapsam?")

    def test_hidden_poll_is_not_listed_and_returns_404_even_for_author(self):
        user = create_user()
        poll = create_poll(user, is_hidden=True)
        self.client.force_login(user)
        self.assertNotContains(self.client.get(reverse("polls:home")), poll.question)
        self.assertEqual(self.client.get(poll.get_absolute_url()).status_code, 404)

    def test_unknown_poll_returns_404(self):
        for poll_id in (999, 10**30):
            with self.subTest(poll_id=poll_id):
                url = reverse("polls:detail", args=[poll_id])
                self.assertEqual(self.client.get(url).status_code, 404)


class PollCreateTests(TestCase):
    url = reverse_lazy("polls:create")

    def setUp(self):
        self.user = create_user()
        self.client.force_login(self.user)

    def post(self, *options, question="Bugün ne yapsam?"):
        return self.client.post(self.url, {"question": question, "option": options})

    def assert_rejected(self, message, *options, **kwargs):
        response = self.post(*options, **kwargs)
        self.assertContains(response, message)
        self.assertFalse(Poll.objects.exists())
        self.assertFalse(Option.objects.exists())
        return response

    def test_visitor_is_sent_to_login_and_back(self):
        self.client.logout()
        login_url = f"{reverse('accounts:login')}?next={self.url}"
        self.assertRedirects(self.client.get(self.url), login_url)
        self.assertRedirects(self.post("a", "b"), login_url)
        self.assertFalse(Poll.objects.exists())
        response = self.client.post(
            login_url, {"username": self.user.email, "password": "x", "next": str(self.url)}
        )
        self.assertRedirects(response, self.url)

    def test_two_to_five_options_are_accepted(self):
        for count in (2, 3, 4, 5):
            with self.subTest(count=count):
                options = [f"Seçenek {i}" for i in range(count)]
                response = self.post(*options)
                poll = Poll.objects.latest("pk")
                self.assertRedirects(response, poll.get_absolute_url())
                self.assertEqual(poll.author, self.user)
                self.assertEqual(
                    list(poll.options.values_list("position", "text")),
                    list(enumerate(options, start=1)),
                )

    def test_too_few_or_too_many_options_are_rejected(self):
        self.assert_rejected("En az 2 seçenek")
        self.assert_rejected("En az 2 seçenek", "tek")
        self.assert_rejected("En fazla 5 seçenek", *"abcdef")

    def test_blank_options_are_not_counted_and_spaces_are_trimmed(self):
        self.assert_rejected("En az 2 seçenek", "tek", "   ", "")
        self.post("  Sinema ", "", "Restoran", " ", "", "")
        self.assertEqual(
            list(Poll.objects.get().options.values_list("position", "text")),
            [(1, "Sinema"), (2, "Restoran")],
        )

    def test_duplicate_options_are_rejected(self):
        for first, second in (
            ("Sinema", " sinema "),
            ("SİNEMA", "sinema"),
            ("ILIK", "ılık"),
            ("evde  kal", "Evde kal"),
        ):
            with self.subTest(first=first, second=second):
                self.assert_rejected("Aynı seçeneği iki kez", first, second)

    def test_similar_turkish_letters_are_different_options(self):
        self.post("kır", "kir")
        self.assertTrue(Poll.objects.exists())

    def test_length_limits(self):
        self.assert_rejected("en fazla 80 karakter", "a" * 81, "b")
        self.assert_rejected("Soru en az 5 karakter", "a", "b", question="Ne ?")
        self.assert_rejected("Soru en az 5 karakter", "a", "b", question="a        b")
        self.assert_rejected("200", "a", "b", question="a" * 201)
        self.assert_rejected("zorunlu", "a", "b", question="   ")
        self.post("a" * 80, "b", question="ç" * 200)
        self.assertTrue(Poll.objects.exists())

    def test_null_characters_are_rejected(self):
        self.assertEqual(self.post("a\x00", "b").status_code, 200)
        self.assertFalse(Poll.objects.exists())

    def test_typed_values_are_kept_after_error(self):
        response = self.assert_rejected("Aynı seçeneği", "Sinema", "sinema", "Tiyatro")
        for text in ("Bugün ne yapsam?", 'value="Sinema"', 'value="Tiyatro"'):
            self.assertContains(response, text)

    def test_form_starts_with_two_option_fields(self):
        self.assertContains(self.client.get(self.url), 'name="option"', count=2)


class MenuTests(TestCase):
    def test_admin_link_is_only_for_staff(self):
        link = f'href="{reverse("admin:index")}"'
        home = reverse("polls:home")
        self.assertNotContains(self.client.get(home), link)
        self.client.force_login(create_user())
        self.assertNotContains(self.client.get(home), link)
        self.client.force_login(create_user("yetkili", is_staff=True))
        self.assertContains(self.client.get(home), link)


class PollAdminTests(TestCase):
    def setUp(self):
        self.admin = create_user("yetkili", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin)
        self.poll = create_poll(create_user())

    def run_action(self, action):
        self.client.post(
            reverse("admin:polls_poll_changelist"),
            {"action": action, "_selected_action": [self.poll.pk]},
        )
        self.poll.refresh_from_db()

    def test_hide_and_show_actions(self):
        self.run_action("hide_polls")
        self.assertTrue(self.poll.is_hidden)
        self.run_action("show_polls")
        self.assertFalse(self.poll.is_hidden)

    def test_poll_can_be_hidden_but_not_edited(self):
        url = reverse("admin:polls_poll_change", args=[self.poll.pk])
        self.assertContains(self.client.get(url), "Sinema")
        self.client.post(
            url,
            {
                "question": "Değişti mi?",
                "is_hidden": "on",
                "options-TOTAL_FORMS": 0,
                "options-INITIAL_FORMS": 0,
            },
        )
        self.poll.refresh_from_db()
        self.assertTrue(self.poll.is_hidden)
        self.assertEqual(self.poll.question, "Bugün ne yapsam?")
        self.assertEqual(self.client.get(reverse("admin:polls_poll_add")).status_code, 403)

    def test_poll_can_be_deleted(self):
        self.client.post(
            reverse("admin:polls_poll_delete", args=[self.poll.pk]), {"post": "yes"}
        )
        self.assertFalse(Poll.objects.exists())
