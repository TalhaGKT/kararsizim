from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse, reverse_lazy
from django.utils import timezone

from accounts.ratelimit import LIMIT_MESSAGE, LIMITS

from .models import Option, Poll, Report, Vote
from .voting import COOKIE_NAME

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
        with self.assertNumQueries(3):  # sayım, anket + kullanıcı, seçenekler + oylar
            self.client.get(self.url)
        with self.assertNumQueries(4):  # çerez artık var: ayrıca kendi oyları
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


class VoteTests(TestCase):
    def setUp(self):
        self.author = create_user("sahip")
        self.member = create_user("uye")
        self.poll = create_poll(self.author)
        self.first, self.second = self.poll.options.all()

    def vote(self, option=None, client=None, poll=None):
        option_id = option.pk if isinstance(option, Option) else option
        return (client or self.client).post(
            reverse("polls:vote", args=[(poll or self.poll).pk]),
            {"option_id": option_id},
            content_type="application/json",
        )

    def assert_already_voted(self, response, option):
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"], "Zaten oy kullandın.")
        self.assertEqual(response.json()["voted_option_id"], option.pk)
        self.assertIn("total_votes", response.json())

    def test_visitor_can_vote_and_gets_results(self):
        for _ in range(2):
            self.vote(self.first, client=Client())
        response = self.vote(self.second)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "voted_option_id": self.second.pk,
                "total_votes": 3,
                "options": [
                    {"id": self.first.pk, "votes": 2, "percent": 67},
                    {"id": self.second.pk, "votes": 1, "percent": 33},
                ],
            },
        )
        self.assertIsNone(Vote.objects.latest("pk").user)

    def test_visitor_cannot_vote_twice_or_change_vote(self):
        self.vote(self.first)
        self.assert_already_voted(self.vote(self.second), self.first)
        self.assertEqual(Vote.objects.get().option, self.first)

    def test_member_cannot_vote_twice_even_from_another_browser(self):
        self.client.force_login(self.member)
        self.vote(self.first)
        self.assertEqual(Vote.objects.get().user, self.member)
        other_browser = Client()
        other_browser.force_login(self.member)
        self.assert_already_voted(self.vote(self.second, client=other_browser), self.first)

    def test_member_cannot_vote_again_after_logout(self):
        self.client.force_login(self.member)
        self.vote(self.first)
        self.client.post(reverse("accounts:logout"))
        self.assert_already_voted(self.vote(self.second), self.first)
        self.assertEqual(Vote.objects.count(), 1)

    def test_visitor_cannot_vote_again_after_login(self):
        self.vote(self.first)
        self.client.force_login(self.member)
        self.assert_already_voted(self.vote(self.second), self.first)

    def test_two_members_can_share_a_browser(self):
        self.client.force_login(self.member)
        self.vote(self.first)
        self.client.force_login(self.author)
        self.assertEqual(self.vote(self.second).status_code, 200)
        self.assertEqual(Vote.objects.count(), 2)

    def test_one_vote_per_poll_not_per_site(self):
        other = create_poll(self.author, "Başka bir soru?")
        self.vote(self.first)
        self.assertEqual(self.vote(other.options.first(), poll=other).status_code, 200)

    def test_author_can_vote_on_own_poll(self):
        self.client.force_login(self.author)
        self.assertEqual(self.vote(self.first).status_code, 200)

    def test_invalid_options_are_rejected(self):
        foreign = create_poll(self.author, "Başka bir soru?").options.first()
        for option in (foreign, 0, -1, 10**30, None, True, str(self.first.pk), [], {}):
            with self.subTest(option=option):
                self.assertEqual(self.vote(option).status_code, 400)
        for body in ("", "bozuk", "[]", "null", "{}", b"\xff"):
            with self.subTest(body=body):
                response = self.client.post(
                    reverse("polls:vote", args=[self.poll.pk]),
                    body,
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400)
        self.assertFalse(Vote.objects.exists())

    def test_hidden_and_unknown_polls_return_404(self):
        Poll.objects.update(is_hidden=True)
        self.assertEqual(self.vote(self.first).status_code, 404)
        url = reverse("polls:vote", args=[999])
        self.assertEqual(
            self.client.post(url, "{}", content_type="application/json").status_code, 404
        )

    def test_simultaneous_vote_is_reported_as_already_voted(self):
        self.vote(self.first)
        # İlk kontrol diğer isteğin oyunu henüz görmemiş gibi: veritabanı kısıtı devreye girer.
        with patch("django.db.models.query.QuerySet.exists", return_value=False):
            response = self.vote(self.second)
        self.assert_already_voted(response, self.first)
        self.assertEqual(Vote.objects.count(), 1)

    def test_database_prevents_duplicate_votes(self):
        token = uuid4()
        for user in (None, self.member):
            data = {"poll": self.poll, "option": self.first, "user": user, "voter_token": token}
            Vote.objects.create(**data)
            with self.subTest(user=user), self.assertRaises(IntegrityError):
                with transaction.atomic():
                    Vote.objects.create(**data)

    def test_vote_requires_post_and_csrf_token(self):
        self.assertEqual(
            self.client.get(reverse("polls:vote", args=[self.poll.pk])).status_code, 405
        )
        self.assertEqual(
            self.vote(self.first, client=Client(enforce_csrf_checks=True)).status_code, 403
        )

    @override_settings(SESSION_COOKIE_SECURE=True)
    def test_cookie_is_protected_and_given_before_voting(self):
        cookie = self.client.get(self.poll.get_absolute_url()).cookies[COOKIE_NAME]
        self.assertTrue(cookie["httponly"])
        self.assertTrue(cookie["secure"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(cookie["max-age"], 60 * 60 * 24 * 365)
        # Sonraki sayfa numarayı değiştirmez.
        self.assertNotIn(COOKIE_NAME, self.client.get(reverse("polls:home")).cookies)

    def test_forged_cookie_is_ignored(self):
        self.vote(self.first)
        token = Vote.objects.get().voter_token
        forger = Client()
        forger.cookies[COOKIE_NAME] = str(token)
        self.assertEqual(self.vote(self.second, client=forger).status_code, 200)
        self.assertNotEqual(Vote.objects.latest("pk").voter_token, token)


class ResultVisibilityTests(TestCase):
    def setUp(self):
        self.author = create_user("sahip")
        self.poll = create_poll(self.author)
        self.option = self.poll.options.first()
        for _ in range(3):
            Vote.objects.create(poll=self.poll, option=self.option, voter_token=uuid4())
        self.urls = (reverse("polls:home"), self.poll.get_absolute_url())

    def test_only_total_is_visible_before_voting(self):
        for url in self.urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "Toplam 3 oy")
                self.assertContains(response, 'type="radio"', count=2)
                self.assertNotContains(response, "%100")
                self.assertNotContains(response, "width:")

    def test_author_sees_results_without_voting_and_can_still_vote(self):
        self.client.force_login(self.author)
        for url in self.urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "%100 · 3 oy")
                self.assertContains(response, 'type="radio"', count=2)

    def test_vote_and_results_survive_reload(self):
        self.client.post(
            reverse("polls:vote", args=[self.poll.pk]),
            {"option_id": self.option.pk},
            content_type="application/json",
        )
        for url in self.urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, "%100 · 4 oy")
                self.assertNotContains(response, 'type="radio"')
                self.assertContains(response, 'class="option-mark">', count=1)
                self.assertContains(response, 'class="option-mark" hidden>', count=1)

    def test_explains_why_another_session_blocks_voting(self):
        url = self.poll.get_absolute_url()
        as_visitor = "Bu tarayıcıdan üye girişi yapılmadan oy verilmiş"
        as_member = "Bu tarayıcıdan üye hesabıyla oy verilmiş"
        vote_url = reverse("polls:vote", args=[self.poll.pk])
        data = {"option_id": self.option.pk}
        member = create_user("uye")

        self.client.post(vote_url, data, content_type="application/json")
        self.assertNotContains(self.client.get(url), "Bu tarayıcıdan")
        self.client.force_login(member)
        self.assertContains(self.client.get(url), as_visitor)

        other = Client()
        other.force_login(member)
        other.post(vote_url, data, content_type="application/json")
        self.assertNotContains(other.get(url), "Bu tarayıcıdan")
        # İlk tarayıcıda artık üyenin kendi oyu da var: açıklama gerekmez.
        self.assertNotContains(self.client.get(url), "Bu tarayıcıdan")
        other.post(reverse("accounts:logout"))
        self.assertContains(other.get(url), as_member)


def add_votes(poll, count):
    for _ in range(count):
        Vote.objects.create(poll=poll, option=poll.options.first(), voter_token=uuid4())


class PopularSortTests(TestCase):
    url = reverse_lazy("polls:home")

    def test_most_voted_first_and_ties_newest_first(self):
        user = create_user()
        old_tie, popular, new_tie, hidden = (
            create_poll(user, f"Soru numara {i}") for i in range(4)
        )
        add_votes(popular, 3)
        add_votes(old_tie, 1)
        add_votes(new_tie, 1)
        add_votes(hidden, 5)
        Poll.objects.filter(pk=hidden.pk).update(is_hidden=True)
        response = self.client.get(self.url, {"sirala": "populer"})
        self.assertEqual(list(response.context["page"]), [popular, new_tie, old_tie])
        self.assertContains(response, "Toplam 3 oy")
        # Bilinmeyen değer varsayılan sıralamaya düşer.
        response = self.client.get(self.url, {"sirala": "x"})
        self.assertEqual(list(response.context["page"]), [new_tie, popular, old_tie])

    def test_pagination_keeps_sort(self):
        user = create_user()
        for i in range(11):
            create_poll(user, f"Soru numara {i}")
        response = self.client.get(self.url, {"sirala": "populer"})
        self.assertContains(response, "?sirala=populer&amp;sayfa=2")

    def test_query_count_does_not_grow_with_polls(self):
        for i in range(5):
            add_votes(create_poll(create_user(f"uye_{i}")), 2)
        with self.assertNumQueries(3):
            self.client.get(self.url, {"sirala": "populer"})


class MyPollsTests(TestCase):
    url = reverse_lazy("polls:mine")

    def setUp(self):
        self.user = create_user()

    def test_visitor_is_sent_to_login(self):
        login_url = f"{reverse('accounts:login')}?next={self.url}"
        self.assertRedirects(self.client.get(self.url), login_url)

    def test_lists_only_own_polls(self):
        own = create_poll(self.user)
        create_poll(create_user("baska"))
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(list(response.context["page"]), [own])
        self.assertNotContains(response, self.user.email)

    def test_empty_state(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.url), "Henüz anket açmadın.")

    def test_hidden_poll_is_labelled_without_link_or_voting(self):
        poll = create_poll(self.user, is_hidden=True)
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertContains(response, "Gizlendi")
        self.assertContains(response, reverse("polls:delete", args=[poll.pk]))
        self.assertNotContains(response, f'"{poll.get_absolute_url()}"')
        self.assertNotContains(response, 'type="radio"')

    def test_query_count_does_not_grow_with_polls(self):
        for _ in range(5):
            create_poll(self.user)
        self.client.force_login(self.user)
        with self.assertNumQueries(6):  # oturum, kullanıcı, sayım, anket, seçenekler, oylar
            self.client.get(self.url)


class PollDeleteTests(TestCase):
    def setUp(self):
        self.author = create_user("sahip")
        self.poll = create_poll(self.author)
        self.url = reverse("polls:delete", args=[self.poll.pk])

    def test_author_can_delete_with_votes(self):
        add_votes(self.poll, 2)
        self.client.force_login(self.author)
        response = self.client.post(self.url, follow=True)
        self.assertRedirects(response, reverse("polls:mine"))
        self.assertContains(response, "Anketin silindi.")
        for model in (Poll, Option, Vote):
            self.assertFalse(model.objects.exists())

    def test_author_can_delete_hidden_poll(self):
        Poll.objects.update(is_hidden=True)
        self.client.force_login(self.author)
        self.client.post(self.url)
        self.assertFalse(Poll.objects.exists())

    def test_others_cannot_delete(self):
        self.assertRedirects(self.client.post(self.url), reverse("accounts:login"))
        # Yönetici bile bu adresten silemez; onun yolu yönetim panelidir.
        for user in (create_user("baska"), create_user("yetkili", is_staff=True)):
            self.client.force_login(user)
            self.assertEqual(self.client.post(self.url).status_code, 404)
        self.assertTrue(Poll.objects.exists())

    def test_requires_post_and_csrf_token(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.author)
        self.assertEqual(strict.post(self.url).status_code, 403)
        self.assertTrue(Poll.objects.exists())

    def test_delete_button_is_shown_only_to_author(self):
        detail = self.poll.get_absolute_url()
        self.assertNotContains(self.client.get(detail), self.url)
        self.client.force_login(self.author)
        self.assertContains(self.client.get(detail), self.url)


class ErrorPageTests(TestCase):
    def test_404_page(self):
        response = self.client.get("/olmayan-sayfa/")
        self.assertContains(response, "Bu sayfayı bulamadık", status_code=404)

    def test_500_page(self):
        self.client.raise_request_exception = False
        with patch("polls.views.render_card_list", side_effect=RuntimeError):
            response = self.client.get(reverse("polls:home"))
        self.assertContains(response, "Bir sorun oluştu", status_code=500)
        self.assertNotContains(response, "Giriş", status_code=500)


class PollLimitTests(TestCase):
    def test_daily_poll_limit_counts_deleted_polls_and_keeps_form(self):
        self.client.force_login(create_user())
        data = {"question": "Bugün ne yapsam?", "option": ["Sinema", "Restoran"]}
        for _ in range(LIMITS["poll"][0]):
            self.assertEqual(self.client.post(reverse("polls:create"), data).status_code, 302)
        Poll.objects.all().delete()
        response = self.client.post(reverse("polls:create"), data)
        self.assertContains(response, "Bir günde en fazla 10 anket")
        self.assertContains(response, "Restoran")
        self.assertFalse(Poll.objects.exists())
        self.client.force_login(create_user("baska"))
        self.assertEqual(self.client.post(reverse("polls:create"), data).status_code, 302)

    def test_vote_limit(self):
        poll = create_poll(create_user())
        data = {"option_id": poll.options.first().pk}
        url = reverse("polls:vote", args=[poll.pk])
        with patch.dict(LIMITS, {"vote": (2, timedelta(minutes=10))}):
            for expected in (200, 200, 429):
                response = Client().post(url, data, content_type="application/json")
                self.assertEqual(response.status_code, expected)
        self.assertEqual(response.json(), {"error": LIMIT_MESSAGE})
        self.assertEqual(Vote.objects.count(), 2)


class ReportTests(TestCase):
    def setUp(self):
        self.author = create_user("sahip")
        self.member = create_user("uye")
        self.poll = create_poll(self.author)
        self.url = reverse("polls:report", args=[self.poll.pk])

    def report(self, reason="spam", client=None):
        return (client or self.client).post(self.url, {"reason": reason}, follow=True)

    def test_visitor_and_member_can_report_once(self):
        for user in (None, self.member):
            with self.subTest(user=user):
                client = Client()
                if user:
                    client.force_login(user)
                self.assertContains(self.report(client=client), "yöneticiye iletildi")
                self.assertContains(self.report("insult", client), "zaten şikâyet ettin")
                self.assertEqual(Report.objects.get(user=user).reason, "spam")

    def test_report_does_not_hide_poll(self):
        self.report()
        self.assertFalse(Poll.objects.get().is_hidden)

    def test_invalid_reason_is_rejected(self):
        for reason in ("", "yok"):
            self.assertContains(self.report(reason), "Şikâyet nedenini seçmelisin")
        self.assertFalse(Report.objects.exists())

    def test_author_cannot_report_own_poll_and_does_not_see_button(self):
        detail = self.poll.get_absolute_url()
        self.assertContains(self.client.get(detail), self.url)
        self.client.force_login(self.author)
        self.assertNotContains(self.client.get(detail), self.url)
        self.report()
        self.assertFalse(Report.objects.exists())

    def test_hidden_poll_and_get_requests_are_rejected(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        Poll.objects.update(is_hidden=True)
        self.assertEqual(self.report().status_code, 404)

    def test_requires_csrf_token(self):
        self.assertEqual(self.report(client=Client(enforce_csrf_checks=True)).status_code, 403)

    def test_simultaneous_report_is_not_an_error(self):
        self.report()
        with patch("django.db.models.query.QuerySet.exists", return_value=False):
            self.assertContains(self.report(), "zaten şikâyet ettin")
        self.assertEqual(Report.objects.count(), 1)

    def test_report_limit(self):
        with patch.dict(LIMITS, {"report": (1, timedelta(hours=1))}):
            self.report()
            self.assertContains(self.report(client=Client()), LIMIT_MESSAGE)
        self.assertEqual(Report.objects.count(), 1)

    def test_admin_lists_hides_and_closes(self):
        self.report()
        other = create_poll(self.author, "Başka bir soru?")
        kept = Report.objects.create(poll=other, reason="other", voter_token=uuid4())
        self.client.force_login(create_user("yetkili", is_staff=True, is_superuser=True))
        url = reverse("admin:polls_report_changelist")
        response = self.client.get(url)
        self.assertContains(response, self.poll.question)
        self.assertNotContains(response, self.author.email)
        reported = Report.objects.get(poll=self.poll)
        for action, report in (("hide_reported_polls", reported), ("mark_reviewed", kept)):
            self.client.post(url, {"action": action, "_selected_action": [report.pk]})
        self.poll.refresh_from_db()
        other.refresh_from_db()
        self.assertTrue(self.poll.is_hidden)
        self.assertFalse(other.is_hidden)
        self.assertFalse(Report.objects.filter(is_reviewed=False).exists())
        self.assertEqual(self.client.get(reverse("admin:polls_report_add")).status_code, 403)
