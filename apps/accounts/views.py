"""Login with a rate limit (P7-01); the other account pages are Django's own views."""

import logging
from urllib.parse import urlencode

from django.contrib.auth import views as auth_views
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import PermissionDenied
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
        typed = request.POST.get("username", "")
        ip = throttle.client_ip(request)
        is_guess = typed.strip() and request.POST.get("password")  # an empty form isn't one
        if is_guess and not throttle.allow_attempt(throttle.normalise_email(typed), ip):
            logger.warning("Login refused by the rate limit (ip=%s)", ip)
            form = LockedLoginForm(request, data={"username": typed})
            return self.render_to_response(self.get_context_data(form=form), status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        throttle.clear(throttle.normalise_email(form.get_user().email))
        return super().form_valid(form)


def admin_login(request):
    """The Django admin's own login has no rate limit: send it to ours."""
    if request.user.is_authenticated and not request.user.is_staff:
        # Our login page would send a signed-in user straight back here, for ever (P7-03).
        raise PermissionDenied("The Django admin is for College Admins with staff access.")
    target = request.GET.get("next") or "/django-admin/"
    return redirect(f"{reverse('login')}?{urlencode({'next': target}, safe='/')}")
