from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

username_validator = RegexValidator(
    regex=r"\A[a-z0-9_]{3,20}\Z",
    message="Kullanıcı adı 3-20 karakter olmalı; yalnızca küçük harf (a-z), rakam ve alt çizgi içerebilir.",
)


class User(AbstractUser):
    """E-posta ile giriş yapan kullanıcı. E-posta herkese açık sayfalarda gösterilmez."""

    username = models.CharField(
        "kullanıcı adı",
        max_length=20,
        unique=True,
        validators=[username_validator],
        error_messages={"unique": "Bu kullanıcı adı alınmış."},
    )
    email = models.EmailField(
        "e-posta",
        unique=True,
        error_messages={"unique": "Bu e-posta adresi zaten kayıtlı."},
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def save(self, *args, **kwargs):
        # Benzersizlik büyük/küçük harften bağımsız olsun diye küçük harfle saklanır.
        self.email = self.email.lower()
        self.username = self.username.lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.username


class RateLimitHit(models.Model):
    """Hız sınırı sayacı; kayıtlar bir gün sonra silinir (accounts/ratelimit.py)."""

    action = models.CharField(max_length=20)
    key = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["action", "key", "created_at"], name="rate_limit_lookup")]
