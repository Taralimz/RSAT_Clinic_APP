from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import path
from django.views.generic import RedirectView

from core.auth_views import RsatLoginView, home, two_factor_setup, two_factor_verify
from core.views import healthz

urlpatterns = [
    path("", home, name="home"),
    path("login/", RsatLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("2fa/setup/", two_factor_setup, name="two_factor_setup"),
    path("2fa/verify/", two_factor_verify, name="two_factor_verify"),
    # Admin has its own password form, which must not sidestep the login flow above.
    path("admin/login/", RedirectView.as_view(pattern_name="login")),
    path("admin/", admin.site.urls),
    path("healthz", healthz, name="healthz"),
]
