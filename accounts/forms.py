from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm

from .models import User
from .ratelimit import LIMIT_MESSAGE, is_limited, record_hit

# Site yetkilisi gibi görünmeyi engellemek için alınamayan adlar.
RESERVED_USERNAMES = {
    "admin",
    "destek",
    "info",
    "kararsizim",
    "moderasyon",
    "moderator",
    "root",
    "sistem",
    "support",
    "yonetici",
    "yonetim",
}


class SignupForm(BaseUserCreationForm):
    class Meta(BaseUserCreationForm.Meta):
        model = User
        fields = ("username", "email")
        help_texts = {
            "username": "3-20 karakter: a-z, 0-9 ve alt çizgi. Anketlerinde bu ad görünür.",
            "email": "Yalnızca giriş için kullanılır, sitede gösterilmez.",
        }
        widgets = {"email": forms.EmailInput(attrs={"autocomplete": "email"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].help_text = "En az 8 karakter. Kolay tahmin edilen bir parola seçme."
        self.fields["password2"].label = "Parola (tekrar)"
        self.fields["password2"].help_text = ""

    # Küçültme burada yapılır; model doğrulayıcıları ve benzersizlik kontrolü bundan sonra çalışır.
    def clean_username(self):
        username = self.cleaned_data["username"].lower()
        if username in RESERVED_USERNAMES:
            raise forms.ValidationError("Bu kullanıcı adı kullanılamaz.")
        return username

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class LimitedLoginMixin:
    """Çok sayıda hatalı denemeden sonra doğru parolayı da bir süre kabul etmez."""

    def clean(self):
        if is_limited(self.request, "login"):
            raise forms.ValidationError(LIMIT_MESSAGE, code="limited")
        try:
            return super().clean()
        except forms.ValidationError:
            record_hit(self.request, "login")
            raise


class AdminLoginForm(LimitedLoginMixin, AdminAuthenticationForm):
    pass


class LoginForm(LimitedLoginMixin, AuthenticationForm):
    # Django bu alana "username" der; bizde değeri e-postadır (USERNAME_FIELD).
    username = forms.EmailField(
        label="E-posta",
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "E-posta veya parola hatalı.",
    }

    def clean_username(self):
        return self.cleaned_data["username"].lower()
