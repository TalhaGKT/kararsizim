from django.conf import settings
from django.core.validators import MinLengthValidator
from django.db import models
from django.urls import reverse

MIN_OPTIONS = 2
MAX_OPTIONS = 5


class PollQuerySet(models.QuerySet):
    def visible(self):
        """Herkese açık sayfalarda gösterilebilen anketler."""
        return self.filter(is_hidden=False)

    def popular(self):
        """En çok oy alan üstte; eşitlikte yeni olan önce gelir."""
        return self.annotate(vote_total=models.Count("votes")).order_by(
            "-vote_total", "-created_at", "-pk"
        )

    def for_cards(self):
        """Anket kartının ihtiyaç duyduğu ilişkileri tek seferde getirir."""
        return self.select_related("author").prefetch_related(
            models.Prefetch("options", queryset=Option.objects.with_votes())
        )


class Poll(models.Model):
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="polls",
        verbose_name="oluşturan",
    )
    question = models.CharField("soru", max_length=200, validators=[MinLengthValidator(5)])
    created_at = models.DateTimeField("oluşturulma", auto_now_add=True, db_index=True)
    is_hidden = models.BooleanField(
        "gizli", default=False, help_text="Gizlenen anket sitede listelenmez ve açılamaz."
    )

    objects = PollQuerySet.as_manager()

    class Meta:
        verbose_name = "anket"
        verbose_name_plural = "anketler"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.question

    def get_absolute_url(self):
        return reverse("polls:detail", args=[self.pk])


class OptionQuerySet(models.QuerySet):
    def with_votes(self):
        return self.annotate(vote_count=models.Count("votes"))


class Option(models.Model):
    poll = models.ForeignKey(
        Poll, on_delete=models.CASCADE, related_name="options", verbose_name="anket"
    )
    text = models.CharField("metin", max_length=80)
    position = models.PositiveSmallIntegerField("sıra")

    objects = OptionQuerySet.as_manager()

    class Meta:
        verbose_name = "seçenek"
        verbose_name_plural = "seçenekler"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["poll", "position"], name="option_unique_position"),
            models.CheckConstraint(
                condition=models.Q(position__gte=1, position__lte=MAX_OPTIONS),
                name="option_position_range",
            ),
        ]

    def __str__(self):
        return self.text


class Vote(models.Model):
    poll = models.ForeignKey(
        Poll, on_delete=models.CASCADE, related_name="votes", verbose_name="anket"
    )
    option = models.ForeignKey(
        Option, on_delete=models.CASCADE, related_name="votes", verbose_name="seçenek"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="votes",
        null=True,
        blank=True,
        verbose_name="üye",
    )
    voter_token = models.UUIDField("tarayıcı numarası")
    created_at = models.DateTimeField("oy zamanı", auto_now_add=True)

    class Meta:
        verbose_name = "oy"
        verbose_name_plural = "oylar"
        constraints = [
            models.UniqueConstraint(
                fields=["poll", "user"],
                condition=models.Q(user__isnull=False),
                name="vote_once_per_user",
            ),
            models.UniqueConstraint(
                fields=["poll", "voter_token"],
                condition=models.Q(user__isnull=True),
                name="vote_once_per_visitor",
            ),
        ]

    def __str__(self):
        return f"{self.poll_id} → {self.option_id}"


class Report(models.Model):
    class Reason(models.TextChoices):
        INAPPROPRIATE = "inappropriate", "Uygunsuz içerik"
        INSULT = "insult", "Hakaret"
        SPAM = "spam", "Spam"
        OTHER = "other", "Diğer"

    poll = models.ForeignKey(
        Poll, on_delete=models.CASCADE, related_name="reports", verbose_name="anket"
    )
    reason = models.CharField("neden", max_length=20, choices=Reason.choices)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reports",
        null=True,
        blank=True,
        verbose_name="şikâyet eden üye",
    )
    voter_token = models.UUIDField("tarayıcı numarası")
    created_at = models.DateTimeField("şikâyet zamanı", auto_now_add=True)
    is_reviewed = models.BooleanField("incelendi", default=False)

    class Meta:
        verbose_name = "şikâyet"
        verbose_name_plural = "şikâyetler"
        ordering = ["is_reviewed", "-created_at", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["poll", "user"],
                condition=models.Q(user__isnull=False),
                name="report_once_per_user",
            ),
            models.UniqueConstraint(
                fields=["poll", "voter_token"],
                condition=models.Q(user__isnull=True),
                name="report_once_per_visitor",
            ),
        ]

    def __str__(self):
        return f"{self.poll}: {self.get_reason_display()}"
