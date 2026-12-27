from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .forms import AdminLoginForm
from .models import User

admin.site.login_form = AdminLoginForm


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    # Varsayılan ekleme formunda e-posta yok; bizde zorunlu.
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("username", "email", "usable_password", "password1", "password2"),
            },
        ),
    )

    def has_delete_permission(self, request, obj=None):
        # Yönetici yanlışlıkla kendi hesabını silip panele erişimini kaybetmesin.
        # Listedeki toplu silme de her hesap için bu kontrolü yapar.
        if obj == request.user:
            return False
        return super().has_delete_permission(request, obj)
