"""Login, logout and password change (API_SPEC §4), using Django's built-in views.

No app namespace: Django's password-change view redirects to the un-namespaced
name "password_change_done".
"""

from django.contrib.auth import views as auth_views
from django.urls import path

urlpatterns = [
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            redirect_authenticated_user=True,  # a logged-in admin goes straight to the console
        ),
        name="login",
    ),
    # Django's LogoutView accepts POST only, so a link or <img> can't log someone out.
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path(
        "password/change/",
        auth_views.PasswordChangeView.as_view(template_name="accounts/password_change.html"),
        name="password_change",
    ),
    path(
        "password/change/done/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="accounts/password_change_done.html"
        ),
        name="password_change_done",
    ),
]
