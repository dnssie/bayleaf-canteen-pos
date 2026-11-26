"""Project URLs: JSON API under /api/, the existing frontend everywhere else.

The frontend keeps its original folder layout and relative links, so pages and
static files are served at the same paths they have on disk (for example
/cashier/take-order.html and /app/script.js).
"""
from django.urls import include, path, re_path

from pos import views

urlpatterns = [
    path("api/", include("pos.urls")),
    path("", views.page, {"page": "index.html"}, name="home"),
    re_path(r"^(?P<page>index\.html)$", views.page),
    re_path(r"^(?P<page>(?:login|cashier|admin)/(?:[\w-]+/)*[\w-]+\.html)$", views.page),
    re_path(r"^(?P<folder>login|cashier|admin)/$", views.directory_index),
    re_path(
        r"^(?P<path>(?:app|assets|css|login|cashier|admin)/(?:[\w.-]+/)*[\w.-]+\.(?:css|js|png|svg|woff2|json|txt))$",
        views.static_file,
    ),
]
