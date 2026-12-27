from django.contrib.auth import login
from django.contrib.auth.views import LoginView as DjangoLoginView
from django.contrib.auth.views import RedirectURLMixin
from django.db import IntegrityError, transaction
from django.shortcuts import redirect
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.generic import FormView

from .forms import LoginForm, SignupForm
from .ratelimit import LIMIT_MESSAGE, is_limited, record_hit


@method_decorator([sensitive_post_parameters(), never_cache], name="dispatch")
class SignupView(RedirectURLMixin, FormView):
    template_name = "accounts/signup.html"
    form_class = SignupForm
    next_page = "polls:home"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(self.get_success_url())
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        if is_limited(self.request, "signup"):
            form.add_error(None, LIMIT_MESSAGE)
            return self.form_invalid(form)
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError:
            # Form doğrulandıktan hemen sonra aynı bilgiler başka bir istekle kaydedildi.
            form.add_error(None, "Bu kullanıcı adı veya e-posta az önce kaydedildi.")
            return self.form_invalid(form)
        record_hit(self.request, "signup")
        login(self.request, user)
        return redirect(self.get_success_url())

    def get_context_data(self, **kwargs):
        return super().get_context_data(next=self.get_redirect_url(), **kwargs)


class LoginView(DjangoLoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True
