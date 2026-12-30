from django.contrib import admin
from django.urls import include, path

from accounts.oauth import OAuthTokenView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("oauth/token", OAuthTokenView.as_view()),
]
