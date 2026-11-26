"""API routes (mounted at /api/ by bayleaf/urls.py)."""
from django.urls import path, re_path

from . import views

urlpatterns = [
    path("login/", views.login),
    path("logout/", views.logout),
    path("session/", views.session_info),
    path("menu/", views.menu_list),
    path("menu/<str:item_id>/", views.menu_detail),
    path("order/", views.order_get_or_save),
    path("order/clear/", views.order_clear),
    path("checkout/", views.checkout),
    path("payment/", views.payment),
    path("transactions/", views.transaction_list),
    path("transactions/<str:transaction_id>/", views.transaction_detail),
    path("admin/menu/", views.admin_menu_create),
    path("admin/menu/<str:item_id>/", views.admin_menu_update),
    path("admin/menu/<str:item_id>/availability/", views.admin_menu_availability),
    path("admin/sales-report/", views.admin_sales_report),
    path("admin/dashboard/", views.admin_dashboard),
    re_path(r"^.*$", views.api_not_found),
]
