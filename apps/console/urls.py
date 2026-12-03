"""Console routes (API_SPEC §5). Every view requires login; writes are POST only."""

from django.urls import path

from . import views

app_name = "console"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
]
