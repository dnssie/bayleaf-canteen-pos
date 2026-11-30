"""Django views: JSON API for the frontend's Fetch calls, plus serving the existing pages.

Every API view goes through `api()`, which enforces the HTTP method and the
signed-in role on the server (hiding buttons in the frontend is not security),
and turns ServiceError / unexpected errors into JSON error responses.
"""
import json
import logging
import uuid
from functools import wraps
from pathlib import Path

from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.utils.html import json_script
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.static import serve

from . import services
from .services import ServiceError

logger = logging.getLogger(__name__)

ROLE_HOME = {"admin": "/admin/dashboard.html", "cashier": "/cashier/take-order.html"}


# ---------------------------------------------------------------- helpers

def current_user(request):
    user = request.session.get("user")
    return user if isinstance(user, dict) and user.get("role") in services.ROLES else None


def error_response(message, status, **extra):
    return JsonResponse({"error": message, **extra}, status=status)


def read_json(request):
    try:
        data = json.loads(request.body.decode("utf-8") or "null")
    except (ValueError, UnicodeDecodeError):
        raise ServiceError("The request could not be read.", 400)
    if not isinstance(data, dict):
        raise ServiceError("The request could not be read.", 400)
    return data


def api(methods=("GET",), roles=None):
    """Decorator: check method + role, pass the session user to the view, return JSON errors."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method not in methods:
                return error_response("Method not allowed.", 405)
            user = current_user(request)
            if roles is not None:
                if user is None:
                    return error_response("Sign in to continue.", 401)
                if user["role"] not in roles:
                    return error_response("You do not have access to this feature.", 403)
            try:
                return view(request, user, *args, **kwargs)
            except ServiceError as error:
                return error_response(error.message, error.status, **error.extra)
            except Exception:  # unexpected: log it, show a safe message
                logger.exception("Unhandled error in %s", view.__name__)
                return error_response("Something went wrong. Please try again.", 500)
        return wrapper
    return decorator


ANY_USER = ("cashier", "admin")


# ---------------------------------------------------------------- authentication

@api(methods=("POST",))
def login(request, user):
    body = read_json(request)
    new_user = services.authenticate(body.get("role"), body.get("username"), body.get("password"))
    request.session.flush()  # discard any old session data and issue a new session id on sign-in
    request.session["user"] = new_user
    return JsonResponse({"user": new_user})


@api(methods=("POST",))
def logout(request, user):
    request.session.flush()
    return JsonResponse({"ok": True})


@api()
def session_info(request, user):
    return JsonResponse({"user": user})


# ---------------------------------------------------------------- menu

@api(roles=ANY_USER)
def menu_list(request, user):
    return JsonResponse({"items": services.get_menu_items(include_inactive=user["role"] == "admin")})


@api(roles=ANY_USER)
def menu_detail(request, user, item_id):
    return JsonResponse({"item": services.get_menu_item(item_id, include_inactive=user["role"] == "admin")})


@api(methods=("POST",), roles=("admin",))
def admin_menu_create(request, user):
    return JsonResponse({"item": services.create_menu_item(read_json(request))}, status=201)


@api(methods=("POST",), roles=("admin",))
def admin_menu_update(request, user, item_id):
    body = read_json(request)
    return JsonResponse({"item": services.update_menu_item(item_id, body, body.get("expected"))})


@api(methods=("POST",), roles=("admin",))
def admin_menu_availability(request, user, item_id):
    body = read_json(request)
    return JsonResponse({"item": services.set_item_availability(item_id, body.get("active"), body.get("expected"))})


# ---------------------------------------------------------------- the cashier's working order

@api(methods=("GET", "POST"), roles=("cashier",))
def order_get_or_save(request, user):
    """GET: the saved order. POST: validate it, store it in this session only, return server totals."""
    if request.method == "GET":
        return JsonResponse({"order": request.session.get("order")})
    order, summary = services.process_order(read_json(request))
    request.session["order"] = order  # a changed order loses its checkout id; a new one is made at checkout
    return JsonResponse({"order": order, **summary})


@api(methods=("POST",), roles=("cashier",))
def order_clear(request, user):
    request.session["order"] = None
    return JsonResponse({"ok": True})


@api(roles=("cashier",))
def checkout(request, user):
    order = request.session.get("order")
    view = services.build_checkout(order, user["name"])
    if not order.get("checkoutId"):
        order = {**order, "checkoutId": uuid.uuid4().hex}
        request.session["order"] = order
    return JsonResponse({**view, "checkoutId": order["checkoutId"]})


@api(methods=("POST",), roles=("cashier",))
def payment(request, user):
    body = read_json(request)
    order = request.session.get("order")
    checkout_id = body.get("checkoutId")
    receipt = services.complete_transaction(order, checkout_id, body.get("cash"), user)
    if order and order.get("checkoutId") == checkout_id:
        request.session["order"] = None
    return JsonResponse({"transaction": receipt})


# ---------------------------------------------------------------- transaction records

@api(roles=ANY_USER)
def transaction_list(request, user):
    return JsonResponse({"transactions": services.get_transaction_records(user)})


@api(roles=ANY_USER)
def transaction_detail(request, user, transaction_id):
    return JsonResponse({"transaction": services.get_transaction(user, transaction_id)})


# ---------------------------------------------------------------- admin sales summaries

def _report_args(request):
    return (
        request.GET.get("period", ""), request.GET.get("anchor"),
        request.GET.get("start"), request.GET.get("end"),
    )


@api(roles=("admin",))
def admin_sales_report(request, user):
    period, anchor, start, end = _report_args(request)
    by_period = {"daily": services.get_daily_sales, "weekly": services.get_weekly_sales, "monthly": services.get_monthly_sales}
    if period in by_period:
        services.report_range(period, anchor)  # validates the date before use
        return JsonResponse(by_period[period](anchor))
    return JsonResponse(services.get_sales_summary(period, anchor, start, end))


@api(roles=("admin",))
def admin_dashboard(request, user):
    return JsonResponse(services.get_dashboard_data(*_report_args(request)))


def api_not_found(request, *args, **kwargs):
    return error_response("This API endpoint does not exist.", 404)


# ---------------------------------------------------------------- pages and static files

def _frontend_file(relative):
    root = Path(settings.FRONTEND_DIR).resolve()
    target = (root / relative).resolve()
    if root not in target.parents or not target.is_file():
        raise Http404("Not found")
    return target


@ensure_csrf_cookie
def page(request, page):
    """Serve an existing HTML page, enforcing the signed-in role for Cashier/Admin screens."""
    target = _frontend_file(page)
    folder, _, name = page.rpartition("/")
    user = current_user(request)
    if folder in ROLE_HOME and name not in ("index.html", "login.html"):
        if user is None:
            return HttpResponseRedirect("/")
        if user["role"] != folder:
            return HttpResponseRedirect(ROLE_HOME[user["role"]])
    boot = {"user": user, "menu": None, "order": None}
    if user:
        boot["menu"] = services.get_menu_items(include_inactive=user["role"] == "admin")
        if user["role"] == "cashier":
            order = request.session.get("order")
            boot["order"] = {k: v for k, v in order.items() if k != "checkoutId"} if order else None
    html = target.read_text(encoding="utf-8")
    tag = json_script(boot, "bayleaf-boot")
    head_end = html.lower().find("</head>")
    html = html[:head_end] + tag + html[head_end:] if head_end >= 0 else tag + html
    response = HttpResponse(html, content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "no-store"
    return response


def directory_index(request, folder):
    return page(request, f"{folder}/index.html")


CONTENT_TYPES = {
    ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json",
    ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8",
}


def static_file(request, path):
    """Serve only whitelisted frontend assets (see bayleaf/urls.py); docs, .py and README are never served."""
    _frontend_file(path)
    response = serve(request, path, document_root=settings.FRONTEND_DIR)
    suffix = Path(path).suffix
    if suffix in CONTENT_TYPES:
        response["Content-Type"] = CONTENT_TYPES[suffix]
    return response
