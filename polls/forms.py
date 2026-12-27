from django import forms
from django.db import transaction

from .models import MAX_OPTIONS, MIN_OPTIONS, Option, Poll

# Tek bir seçeneği temizler: boşlukları kırpar, uzunluğu ve geçersiz karakterleri denetler.
option_field = forms.CharField(
    required=False,
    max_length=80,
    error_messages={"max_length": "Her seçenek en fazla 80 karakter olabilir."},
)


def comparison_key(text):
    """Büyük/küçük harf ve boşluk farkını yok sayar (Türkçe I/ı ve İ/i dahil)."""
    return " ".join(text.replace("İ", "i").replace("I", "ı").casefold().split())


class PollForm(forms.ModelForm):
    """Soru ve aynı adla ("option") gönderilen 2-5 seçenek."""

    class Meta:
        model = Poll
        fields = ("question",)
        widgets = {
            "question": forms.Textarea(
                attrs={"rows": 3, "placeholder": "Bugün sinemaya mı gitsem, restorana mı?"}
            )
        }
        error_messages = {"question": {"min_length": "Soru en az 5 karakter olmalı."}}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["question"].widget.attrs["minlength"] = 5
        self.cleaned_options = []

    @property
    def option_values(self):
        """Formda gösterilecek seçenek alanları; hatadan sonra yazılanlar korunur."""
        values = self.data.getlist("option") if self.is_bound else []
        return values + [""] * (MIN_OPTIONS - len(values))

    def clean_question(self):
        return " ".join(self.cleaned_data["question"].split())

    def clean(self):
        cleaned_data = super().clean()
        options = [option_field.clean(value) for value in self.data.getlist("option")]
        options = [text for text in options if text]
        if len(options) < MIN_OPTIONS:
            raise forms.ValidationError(f"En az {MIN_OPTIONS} seçenek yazmalısın.")
        if len(options) > MAX_OPTIONS:
            raise forms.ValidationError(f"En fazla {MAX_OPTIONS} seçenek ekleyebilirsin.")
        if len({comparison_key(text) for text in options}) < len(options):
            raise forms.ValidationError("Aynı seçeneği iki kez yazamazsın.")
        self.cleaned_options = options
        return cleaned_data

    @transaction.atomic
    def save_for(self, author):
        self.instance.author = author
        poll = self.save()
        Option.objects.bulk_create(
            Option(poll=poll, text=text, position=position)
            for position, text in enumerate(self.cleaned_options, start=1)
        )
        return poll
