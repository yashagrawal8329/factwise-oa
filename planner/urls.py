"""Root URL configuration."""

from django.urls import include, path

from api.views import index

urlpatterns = [
    path("", index, name="index"),
    path("api/", include("api.urls")),
]
