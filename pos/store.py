"""MySQL-backed storage via the Django ORM (see pos/models.py).

Exposes the same small interface (all / get / add / replace / lock /
find_by_checkout / next_sequence) that pos/services.py already calls, so
services.py did not need to be rewritten — see pos/tests/fakes.py for the
pure-Python stand-in used by the offline unit tests, which implements the
identical interface without needing Django or a database at all.

Money crosses the boundary here: the rest of the application (services.py,
the frontend) works in integer centavos throughout; this file converts to/from
DECIMAL pesos only when talking to MySQL, using exact Decimal arithmetic.
"""
import threading
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError
from django.db import transaction as db_transaction

from .models import MenuItem, Transaction, TransactionItem, User

CENTS = Decimal("100")


def _pesos(cents):
    """Integer centavos -> Decimal pesos, for a DECIMAL column."""
    return (Decimal(cents) / CENTS).quantize(Decimal("0.01"))


def _cents(pesos):
    """Decimal pesos (as read back from a DECIMAL column) -> integer centavos."""
    return int((Decimal(pesos) * CENTS).to_integral_value(rounding=ROUND_HALF_UP))


class MenuStore:
    def all(self):
        return [self._serialize(obj) for obj in MenuItem.objects.order_by("id")]

    def get(self, item_id):
        if not isinstance(item_id, str):
            return None
        obj = MenuItem.objects.filter(pk=item_id).first()
        return self._serialize(obj) if obj else None

    def add(self, item):
        try:
            MenuItem.objects.create(
                id=item["id"], name=item["name"], category=item["category"],
                price=_pesos(item["price"]), image=item.get("image"), active=item["active"],
            )
        except IntegrityError as error:
            raise ValueError("An item with this name already exists.") from error

    def replace(self, item):
        try:
            updated = MenuItem.objects.filter(pk=item["id"]).update(
                name=item["name"], category=item["category"], price=_pesos(item["price"]),
                image=item.get("image"), active=item["active"],
            )
        except IntegrityError as error:
            raise ValueError("An item with this name already exists.") from error
        if not updated:
            raise KeyError(item["id"])

    def reset(self):
        MenuItem.objects.all().delete()

    @staticmethod
    def _serialize(obj):
        data = {"id": obj.id, "name": obj.name, "category": obj.category, "price": _cents(obj.price), "active": obj.active}
        if obj.image:
            data["image"] = obj.image
        return data


class TransactionStore:
    """`lock` serializes requests within this process; the UNIQUE constraints on
    `checkout_id` and `reference` (see models.py) are the real safety net across
    processes — `add()` falls back to them when two requests race."""

    def __init__(self):
        self.lock = threading.RLock()

    def all(self):
        query = Transaction.objects.select_related("cashier").prefetch_related("items")
        return [self._serialize(obj) for obj in query.all()]

    def get(self, reference):
        if not isinstance(reference, str):
            return None
        query = Transaction.objects.select_related("cashier").prefetch_related("items")
        obj = query.filter(reference=reference).first()
        return self._serialize(obj) if obj else None

    def find_by_checkout(self, checkout_id):
        if not isinstance(checkout_id, str):
            return None
        query = Transaction.objects.select_related("cashier").prefetch_related("items")
        obj = query.filter(checkout_id=checkout_id).first()
        return self._serialize(obj) if obj else None

    def next_sequence(self, day_stamp):
        """Next running number for BL-<day_stamp>-NNN (day_stamp is 'YYYYMMDD')."""
        day = date(int(day_stamp[:4]), int(day_stamp[4:6]), int(day_stamp[6:8]))
        return Transaction.objects.filter(day=day).count() + 1

    def add(self, transaction):
        """Insert the transaction and its items in one atomic write. If another
        request already recorded this checkout_id, return that existing row
        instead of raising, so a resubmitted payment stays idempotent even
        across two server processes (which would not share `lock`)."""
        attempt_data = transaction
        for attempt in range(5):
            try:
                with db_transaction.atomic():
                    cashier = User.objects.get(username=attempt_data["cashierUsername"])
                    obj = Transaction.objects.create(
                        reference=attempt_data["id"], checkout_id=attempt_data["checkoutId"], cashier=cashier,
                        cashier_name=attempt_data["cashier"], order_type=attempt_data["orderType"],
                        subtotal=_pesos(attempt_data["subtotal"]), discount=_pesos(attempt_data["discount"]),
                        total=_pesos(attempt_data["total"]), cash=_pesos(attempt_data["cash"]),
                        change=_pesos(attempt_data["change"]), item_count=attempt_data["count"],
                        created_at=datetime.fromisoformat(attempt_data["createdAt"].replace("Z", "+00:00")),
                        day=date.fromisoformat(attempt_data["day"]),
                    )
                    TransactionItem.objects.bulk_create([
                        TransactionItem(
                            transaction=obj, menu_item_id=item.get("menuId"), name=item["name"],
                            unit_price=_pesos(item["unitPrice"]), quantity=item["quantity"],
                            subtotal=_pesos(item["unitPrice"] * item["quantity"]),
                            components=",".join(item["components"]),
                        )
                        for item in attempt_data["items"]
                    ])
                return self._serialize(obj, items=list(obj.items.all()))
            except IntegrityError:
                existing = self.find_by_checkout(attempt_data["checkoutId"])
                if existing:
                    return existing
                if attempt == 4:
                    raise
                # The collision was on `reference` (two concurrent sales on the same day): retry with a fresh number.
                day_stamp = attempt_data["day"].replace("-", "")
                sequence = self.next_sequence(day_stamp)
                attempt_data = {**attempt_data, "id": f"BL-{day_stamp}-{sequence:03d}"}
        raise RuntimeError("Could not record the transaction after several attempts.")  # pragma: no cover

    def reset(self):
        Transaction.objects.all().delete()

    @staticmethod
    def _serialize(obj, items=None):
        items = items if items is not None else list(obj.items.all())
        return {
            "id": obj.reference, "checkoutId": obj.checkout_id, "cashierUsername": obj.cashier.username,
            "cashier": obj.cashier_name, "orderType": obj.order_type,
            "subtotal": _cents(obj.subtotal), "discount": _cents(obj.discount), "total": _cents(obj.total),
            "cash": _cents(obj.cash), "change": _cents(obj.change), "count": obj.item_count,
            "createdAt": obj.created_at.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "day": obj.day.isoformat(),
            "items": [
                {
                    "name": item.name, "quantity": item.quantity, "unitPrice": _cents(item.unit_price),
                    "components": item.components.split(",") if item.components else [],
                    "menuId": item.menu_item_id,
                }
                for item in items
            ],
        }


class UserStore:
    def get_by_username(self, username):
        if not isinstance(username, str):
            return None
        obj = User.objects.filter(username=username).first()
        if obj is None:
            return None
        return {"username": obj.username, "name": obj.name, "role": obj.role, "passwordHash": obj.password_hash}


menu = MenuStore()
transactions = TransactionStore()
users = UserStore()
