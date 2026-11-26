"""Business logic for the Bayleaf Canteen POS.

Pure Python: no Django or database import, so this module (and its tests,
pos/tests/test_services.py) run with no Django and no MySQL installed. The
storage backend is injected rather than imported directly — see set_store()
below — so the same code runs against the real MySQL-backed pos/store.py in
production and against the in-memory pos/tests/fakes.py in offline tests.
All money is integer centavos (as in the frontend); pos/store.py converts
to/from DECIMAL pesos only at the MySQL boundary.
"""
import json
import re
import uuid
from datetime import date, datetime, timedelta, timezone

from . import security

# The storage backend. None until set_store() is called (by pos.apps.PosConfig.ready()
# in production, or by a test's setUp); every store.xxx access below happens at call
# time, so this module itself never imports Django or a database driver.
store = None


def set_store(module):
    """Inject the storage backend: pos.store (Django ORM + MySQL) or pos.tests.fakes."""
    global store
    store = module

# Asia/Manila has no daylight saving, so a fixed offset avoids needing tzdata.
MANILA = timezone(timedelta(hours=8))

CATEGORIES = ("Ulam", "Gulay", "Rice", "Add-ons")
ORDER_TYPES = ("Dine-in", "Takeout")
EMPLOYEE_DISCOUNT_CENTS = 1000  # existing demonstration discount, unchanged
MAX_QUANTITY = 999
MAX_CART_LINES = 100
MAX_PRICE_CENTS = 10_000_000
MAX_CASH_CENTS = 100_000_000

MEALS = {
    "U1R1": {"name": "1 Ulam + 1 Rice", "price": 7000, "categories": ("Ulam", "Rice")},
    "U2R1": {"name": "2 Ulam + 1 Rice", "price": 11000, "categories": ("Ulam", "Ulam", "Rice")},
    "V1R1": {"name": "1 Gulay + 1 Rice", "price": 4500, "categories": ("Gulay", "Rice")},
}

ROLES = ("cashier", "admin")

# A fixed, never-matching hash so a lookup of an unknown username still spends time verifying a
# password (pbkdf2 is deliberately slow); without this, "no such user" would answer measurably
# faster than "wrong password", letting a caller probe which usernames exist.
_DUMMY_HASH = security.hash_password("not-a-real-password", salt="0" * 32)


class ServiceError(Exception):
    """An expected, user-readable failure. `status` is the HTTP status the view returns."""

    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message = message
        self.status = status
        self.extra = extra


def now():
    return datetime.now(timezone.utc)


def day_key(moment):
    """YYYY-MM-DD in Asia/Manila for an aware datetime."""
    return moment.astimezone(MANILA).strftime("%Y-%m-%d")


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


# ---------------------------------------------------------------- authentication

def authenticate(role, username, password):
    """Check the `users` table for the login form of `role`. Returns the session user dict."""
    if role not in ROLES:
        raise ServiceError("Choose a valid sign-in role.", 400)
    if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or not password:
        raise ServiceError("Please enter your username and password.", 400, state="empty-fields")
    account = store.users.get_by_username(username.strip())
    if account and account["role"] == role:
        if security.verify_password(password, account["passwordHash"]):
            return {"role": role, "username": account["username"], "name": account["name"]}
        raise ServiceError("Incorrect password. Please try again.", 401, state="incorrect-password")
    security.verify_password(password, _DUMMY_HASH)  # constant-time filler; see _DUMMY_HASH
    if account is None:
        raise ServiceError("Invalid username or password. Please try again.", 401, state="invalid-credentials")
    raise ServiceError("Username not found. Please check your username.", 401, state="incorrect-username")


# ---------------------------------------------------------------- menu

def get_menu_items(include_inactive=False):
    return [m for m in store.menu.all() if include_inactive or m["active"]]


def get_menu_item(item_id, include_inactive=False):
    item = store.menu.get(item_id) if isinstance(item_id, str) else None
    if item is None or (not item["active"] and not include_inactive):
        raise ServiceError("This menu item was not found.", 404)
    return item


def validate_item(item_id):
    """An orderable item must exist and be active."""
    item = store.menu.get(item_id) if isinstance(item_id, str) else None
    if item is None or not item["active"]:
        raise ServiceError("An item is unavailable. Review your order.", 400)
    return item


def validate_menu_values(values):
    if not isinstance(values, dict):
        raise ServiceError("Invalid menu item data.", 400)
    name = values.get("name")
    name = name.strip() if isinstance(name, str) else ""
    category = values.get("category")
    price = values.get("price")
    if not name or len(name) > 80:
        raise ServiceError("Enter an item name (up to 80 characters).", 400)
    if category not in CATEGORIES:
        raise ServiceError("Select a listed category.", 400)
    if not is_int(price) or not 0 <= price <= MAX_PRICE_CENTS:
        raise ServiceError("Enter a valid non-negative price.", 400)
    return name, category, price


def _check_expected(item, expected):
    """Optimistic check: reject when the admin edited a stale copy of the item."""
    if expected is None:
        return
    try:
        seen = json.loads(expected) if isinstance(expected, str) else expected
        if not isinstance(seen, dict):
            raise ValueError
    except ValueError:
        raise ServiceError("Invalid item version.", 400)
    if any(seen.get(k) != item.get(k) for k in ("id", "name", "category", "price", "active")):
        raise ServiceError("This item changed in another page. Close and reopen the form to review it.", 409)


def create_menu_item(values):
    name, category, price = validate_menu_values(values)
    item = {"id": "menu-" + uuid.uuid4().hex, "name": name, "category": category, "price": price, "active": True}
    try:
        store.menu.add(item)
    except ValueError as error:
        raise ServiceError(str(error), 409)
    return item


def update_menu_item(item_id, values, expected=None):
    item = get_menu_item(item_id, include_inactive=True)
    _check_expected(item, expected)
    item["name"], item["category"], item["price"] = validate_menu_values(values)
    try:
        store.menu.replace(item)
    except ValueError as error:
        raise ServiceError(str(error), 409)
    return item


def set_item_availability(item_id, active, expected=None):
    if not isinstance(active, bool):
        raise ServiceError("Invalid availability value.", 400)
    item = get_menu_item(item_id, include_inactive=True)
    _check_expected(item, expected)
    item["active"] = active
    store.menu.replace(item)
    return item


# ---------------------------------------------------------------- orders

def validate_quantity(quantity):
    if not is_int(quantity) or not 1 <= quantity <= MAX_QUANTITY:
        raise ServiceError(f"Quantity must be a whole number from 1 to {MAX_QUANTITY}.", 400)
    return quantity


def validate_meal(variant, components):
    meal = MEALS.get(variant) if isinstance(variant, str) else None
    if meal is None or not isinstance(components, list) or len(components) != len(meal["categories"]):
        raise ServiceError("A meal selection is invalid. Review your order.", 400)
    for component_id, category in zip(components, meal["categories"]):
        if validate_item(component_id)["category"] != category:
            raise ServiceError("A meal selection is invalid. Review your order.", 400)


def normalize_line(raw):
    """Validate one cart line sent by the frontend and return a clean copy."""
    if not isinstance(raw, dict):
        raise ServiceError("An order item is invalid. Review your order.", 400)
    quantity = validate_quantity(raw.get("quantity"))
    if raw.get("kind") == "item":
        validate_item(raw.get("menuId"))
        return {"kind": "item", "menuId": raw["menuId"], "quantity": quantity}
    if raw.get("kind") == "meal":
        validate_meal(raw.get("variant"), raw.get("components"))
        return {"kind": "meal", "variant": raw["variant"], "components": list(raw["components"]), "quantity": quantity}
    raise ServiceError("An order item is invalid. Review your order.", 400)


def unit_price(line):
    return MEALS[line["variant"]]["price"] if line["kind"] == "meal" else store.menu.get(line["menuId"])["price"]


def calculate_subtotal(line):
    return unit_price(line) * line["quantity"]


def calculate_total(cart, discount_on=False):
    subtotal = sum(calculate_subtotal(line) for line in cart)
    discount = min(EMPLOYEE_DISCOUNT_CENTS, subtotal) if discount_on and subtotal > 0 else 0
    count = sum(line["quantity"] * (len(line["components"]) if line["kind"] == "meal" else 1) for line in cart)
    return {"subtotal": subtotal, "discount": discount, "total": subtotal - discount, "count": count, "lines": len(cart)}


def _sanitize_draft(draft):
    """The unfinished meal builder is UI state; keep only its expected shape."""
    if draft is None:
        return None
    if not isinstance(draft, dict) or draft.get("variant") not in MEALS:
        raise ServiceError("A meal selection is invalid. Review your order.", 400)
    slots = draft.get("slots")
    if not isinstance(slots, list) or len(slots) != len(MEALS[draft["variant"]]["categories"]) or not all(isinstance(s, str) and len(s) <= 64 for s in slots):
        raise ServiceError("A meal selection is invalid. Review your order.", 400)
    clean = {"variant": draft["variant"], "slots": list(slots)}
    if isinstance(draft.get("editKey"), str) and len(draft["editKey"]) <= 300:
        clean["editKey"] = draft["editKey"]
    return clean


def process_order(payload):
    """Validate and normalise the cashier's working order. Returns (order, summary).

    `order` is what gets stored in the session; `summary` holds server-calculated
    totals and per-line prices for the frontend to display.
    """
    if not isinstance(payload, dict) or payload.get("version") != 1:
        raise ServiceError("Invalid order data.", 400)
    raw_cart = payload.get("cart")
    if not isinstance(raw_cart, list) or len(raw_cart) > MAX_CART_LINES:
        raise ServiceError(f"An order can have at most {MAX_CART_LINES} lines.", 400)
    cart = [normalize_line(line) for line in raw_cart]
    category = payload.get("category")
    search = payload.get("search")
    seen = payload.get("activeMenuIds")
    order = {
        "version": 1,
        "cart": cart,
        "draft": _sanitize_draft(payload.get("draft")),
        "discountOn": payload.get("discountOn") is True,
        "category": category if category in ("All",) + CATEGORIES else "All",
        "search": search[:100] if isinstance(search, str) else "",
        "orderType": "Takeout" if payload.get("orderType") == "Takeout" else "Dine-in",
        "activeMenuIds": [i for i in seen if isinstance(i, str)][:500] if isinstance(seen, list) else [],
    }
    summary = {
        "totals": calculate_total(cart, order["discountOn"]),
        "lines": [{"unitPrice": unit_price(line), "subtotal": calculate_subtotal(line)} for line in cart],
    }
    return order, summary


def build_checkout(order, cashier_name):
    """Strict check of the stored order before payment; returns the checkout view."""
    if not order or not order.get("cart"):
        raise ServiceError("Your order is empty. Return to Take Order to add items.", 400)
    if order.get("draft"):
        raise ServiceError("Finish or cancel the meal selection before payment.", 400)
    cart = [normalize_line(line) for line in order["cart"]]  # re-validated: the menu may have changed
    totals = calculate_total(cart, order.get("discountOn") is True)
    items = []
    for line in cart:
        if line["kind"] == "meal":
            name = f"{line['variant']} — {MEALS[line['variant']]['name']}"
            components = [store.menu.get(i)["name"] for i in line["components"]]
        else:
            name, components = store.menu.get(line["menuId"])["name"], []
        items.append({"name": name, "quantity": line["quantity"], "unitPrice": unit_price(line), "components": components, "menuId": line.get("menuId")})
    return {
        "subtotal": totals["subtotal"], "discount": totals["discount"], "total": totals["total"], "count": totals["count"],
        "orderType": "Takeout" if order.get("orderType") == "Takeout" else "Dine-in",
        "cashier": cashier_name, "items": items,
    }


# ---------------------------------------------------------------- payment

def validate_payment(cash, total):
    """Cash only. Must be a whole number of centavos and cover the total."""
    if not is_int(cash) or not 0 <= cash <= MAX_CASH_CENTS:
        raise ServiceError("Enter a valid cash amount.", 400)
    if cash < total:
        raise ServiceError("Collect the full amount before confirming payment.", 400)


def calculate_change(cash, total):
    return cash - total


def public_transaction(transaction):
    hidden = ("checkoutId", "cashierUsername", "day")
    return {k: v for k, v in transaction.items() if k not in hidden}


def save_transaction(transaction):
    # The store's return value is the authoritative saved record: on a race between two
    # requests for the same checkout_id, it may be the other request's record rather than
    # this one (see pos.store.TransactionStore.add), so callers must use it, not `transaction`.
    return store.transactions.add(transaction)


def complete_transaction(order, checkout_id, cash, user):
    """Record one cash payment. Repeating a checkout_id returns the original receipt."""
    if not isinstance(checkout_id, str) or not 1 <= len(checkout_id) <= 64:
        raise ServiceError("This order changed in another page. Return to Take Order and review it.", 409)
    with store.transactions.lock:  # check-then-save must be atomic
        previous = store.transactions.find_by_checkout(checkout_id)
        if previous:
            if previous["cashierUsername"] != user["username"]:
                raise ServiceError("You do not have access to this transaction.", 403)
            return public_transaction(previous)
        if not order or order.get("checkoutId") != checkout_id:
            raise ServiceError("This order changed in another page. Return to Take Order and review it.", 409)
        view = build_checkout(order, user["name"])
        validate_payment(cash, view["total"])
        moment = now()
        day = day_key(moment)
        sequence = store.transactions.next_sequence(day.replace("-", ""))
        transaction = {
            **view,
            "checkoutId": checkout_id,
            "cashierUsername": user["username"],
            "id": f"BL-{day.replace('-', '')}-{sequence:03d}",
            "createdAt": moment.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "day": day,
            "cash": cash,
            "change": calculate_change(cash, view["total"]),
        }
        saved = save_transaction(transaction)
        return public_transaction(saved)


# ---------------------------------------------------------------- transaction records

def _newest_first(transactions):
    return sorted(transactions, key=lambda t: (t["createdAt"], t["id"]), reverse=True)


def _may_view(user, transaction):
    """Admins see everything; a cashier sees only their own transactions from today."""
    if user["role"] == "admin":
        return True
    return transaction["cashierUsername"] == user["username"] and transaction["day"] == day_key(now())


def get_transaction_records(user):
    return [public_transaction(t) for t in _newest_first(store.transactions.all()) if _may_view(user, t)]


def get_transaction(user, transaction_id):
    transaction = store.transactions.get(transaction_id) if isinstance(transaction_id, str) else None
    if transaction is None:
        raise ServiceError("Transaction not found.", 404)
    if not _may_view(user, transaction):
        raise ServiceError("You do not have access to this transaction.", 403)
    return public_transaction(transaction)


# ---------------------------------------------------------------- sales summaries (admin)

def parse_day(text):
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def report_range(period, anchor=None, start=None, end=None):
    """Inclusive date range for daily / Sunday–Saturday weekly / monthly / custom reports."""
    if period == "custom":
        first, last = parse_day(start), parse_day(end)
        if first is None or last is None or last < first:
            raise ServiceError("Choose a valid start and end date.", 400)
        return first, last
    day = parse_day(anchor)
    if day is None:
        raise ServiceError("Choose a valid report date.", 400)
    if period == "daily":
        return day, day
    if period == "weekly":
        first = day - timedelta(days=(day.weekday() + 1) % 7)  # back to Sunday
        return first, first + timedelta(days=6)
    if period == "monthly":
        first = day.replace(day=1)
        following = (first + timedelta(days=32)).replace(day=1)
        return first, following - timedelta(days=1)
    raise ServiceError("Choose a listed report period.", 400)


def _summarize(transactions):
    gross = sum(t["subtotal"] for t in transactions)
    discount = sum(t["discount"] for t in transactions)
    net = sum(t["total"] for t in transactions)
    count = len(transactions)
    average = (2 * net + count) // (2 * count) if count else 0  # round half up, like Math.round
    return {"gross": gross, "discount": discount, "net": net, "count": count, "average": average}


def _in_range(transactions, first, last):
    return [t for t in transactions if first.isoformat() <= t["day"] <= last.isoformat()]


def _bucket_ranges(period, first, last):
    if period == "weekly":
        return [(first + timedelta(days=i),) * 2 for i in range(7)]
    if period == "monthly":
        return [(first.replace(day=a), first.replace(day=b)) for a, b in ((1, 7), (8, 14), (15, 21), (22, last.day))]
    return [(first, last)]


def get_sales_summary(period, anchor=None, start=None, end=None):
    first, last = report_range(period, anchor, start, end)
    everything = _newest_first(store.transactions.all())
    selected = _in_range(everything, first, last)
    buckets = [
        {"start": a.isoformat(), "end": b.isoformat(), **_summarize(_in_range(selected, a, b))}
        for a, b in _bucket_ranges(period, first, last)
    ]
    return {
        "period": period, "start": first.isoformat(), "end": last.isoformat(),
        **_summarize(selected),
        "transactions": [public_transaction(t) for t in selected],
        "buckets": buckets,
    }


def get_daily_sales(anchor):
    return get_sales_summary("daily", anchor)


def get_weekly_sales(anchor):
    return get_sales_summary("weekly", anchor)


def get_monthly_sales(anchor):
    return get_sales_summary("monthly", anchor)


def get_dashboard_data(period, anchor=None, start=None, end=None):
    """Dashboard metrics and chart buckets plus the five most recent transactions."""
    summary = get_sales_summary(period, anchor, start, end)
    summary["recent"] = summary.pop("transactions")[:5]
    return summary
