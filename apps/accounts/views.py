"""Login with a rate limit (P7-01); the other account pages are Django's own views."""

import logging
from urllib.parse import urlencode

from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.forms.utils import ErrorDict
from django.shortcuts import redirect
from django.urls import reverse

from . import throttle

logger = logging.getLogger(__name__)


class LockedLoginForm(AuthenticationForm):
    """The login form while the rate limit applies: its only check is the refusal itself,
    so no password is looked at (authenticate() is never called)."""

    def full_clean(self):
        self._errors = ErrorDict()
        self.cleaned_data = {}
        self.add_error(None, throttle.LOCKED_MESSAGE)


class RateLimitedLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True  # a logged-in admin goes straight to the console

    def post(self, request, *args, **kwargs):
        email = throttle.normalise_email(request.POST.get("username"))
        ip = throttle.client_ip(request)
        if throttle.is_locked(email, ip):
            logger.warning("Login refused by the rate limit (ip=%s)", ip)
            form = LockedLoginForm(request, data={"username": request.POST.get("username", "")})
            return self.render_to_response(self.get_context_data(form=form), status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        throttle.clear(throttle.normalise_email(form.get_user().email))
        return super().form_valid(form)

    def form_invalid(self, form):
        email = throttle.normalise_email(self.request.POST.get("username"))
        if email and self.request.POST.get("password"):  # an empty form isn't a guess
            throttle.record_failure(email, throttle.client_ip(self.request))
        return super().form_invalid(form)


def admin_login(request):
    """The Django admin's own login has no rate limit: send it to ours."""
    target = request.GET.get("next") or "/django-admin/"
    return redirect(f"{reverse('login')}?{urlencode({'next': target}, safe='/')}")
