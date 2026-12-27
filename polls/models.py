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

    def for_cards(self):
        """Anket kartının ihtiyaç duyduğu ilişkileri tek seferde getirir."""
        return self.select_related("author").prefetch_related("options")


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


class Option(models.Model):
    poll = models.ForeignKey(
        Poll, on_delete=models.CASCADE, related_name="options", verbose_name="anket"
    )
    text = models.CharField("metin", max_length=80)
    position = models.PositiveSmallIntegerField("sıra")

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
