"""In-memory stand-in for pos/store.py, used only by the offline tests in this
folder. Implements the exact same interface pos/services.py calls (all / get /
add / replace / lock / find_by_checkout / next_sequence / users.get_by_username),
so the business-rule tests exercise the real pos/services.py code against this
fake, with no Django and no MySQL needed. pos/store.py (the real, MySQL-backed
implementation used by the running application) is the only other thing that
needs to satisfy this same interface.
"""
import threading
from copy import deepcopy

from pos import security

# id, name, category, price in centavos, image, active — matches pos/store.py's seed data
# and canteen_pos_database.sql's INITIAL menu INSERTs.
_SEED_MENU = [
    ("adobo", "Chicken Adobo", "Ulam", 5500, "0319a.png", True),
    ("menudo", "Pork Menudo", "Ulam", 5000, "f9381.png", True),
    ("giniling", "Pork Giniling", "Ulam", 4500, "821cd.png", True),
    ("afritada", "Chicken Afritada", "Ulam", 5500, "dda82.png", True),
    ("sinigang", "Pork Sinigang", "Ulam", 5500, "b63e3.png", True),
    ("bistek", "Bistek Tagalog", "Ulam", 6000, "95ec0.png", True),
    ("chicken", "Fried Chicken", "Ulam", 5500, "e3369.png", True),
    ("bicol", "Pork Bicol Express", "Ulam", 5500, None, False),
    ("bbq", "Pork BBQ", "Ulam", 3500, "69b2f.png", True),
    ("fish", "Fried Fish", "Ulam", 4500, "2fb7c.png", True),
    ("pinakbet", "Pinakbet", "Gulay", 3500, "b848c.png", True),
    ("sayote", "Ginisang Sayote", "Gulay", 3000, "495b9.png", True),
    ("monggo", "Ginisang Monggo", "Gulay", 3000, "aafa3.png", True),
    ("chopsuey", "Chopsuey", "Gulay", 3500, "63476.png", True),
    ("ampalaya", "Ginisang Ampalaya", "Gulay", 3000, "79555.png", True),
    ("laing", "Laing", "Gulay", 3500, "ea7b2.png", True),
    ("steamed", "Steamed Rice", "Rice", 1500, "fee3e.png", True),
    ("fried", "Fried Rice", "Rice", 2000, "038fc.png", True),
    ("chips", "Assorted Chips", "Add-ons", 1000, "28115.png", True),
]

# Same demo accounts as canteen_pos_database.sql's seed INSERTs, hashed the same way.
_SEED_USERS = [
    ("mia.santos", "Mia Santos", "cashier", "BayleafDemo1!"),
    ("ana.reyes", "Ana Reyes", "admin", "BayleafDemo1!"),
]


def _seed_menu():
    items = []
    for item_id, name, category, price, image, active in _SEED_MENU:
        item = {"id": item_id, "name": name, "category": category, "price": price}
        if image:
            item["image"] = image
        item["active"] = active
        items.append(item)
    return items


def _seed_users():
    return [
        {"username": u, "name": n, "role": r, "passwordHash": security.hash_password(p)}
        for u, n, r, p in _SEED_USERS
    ]


class MenuStore:
    def __init__(self):
        self._lock = threading.RLock()
        self._items = _seed_menu()

    def all(self):
        with self._lock:
            return deepcopy(self._items)

    def get(self, item_id):
        with self._lock:
            for item in self._items:
                if item["id"] == item_id:
                    return deepcopy(item)
        return None

    def add(self, item):
        with self._lock:
            if any(existing["name"] == item["name"] for existing in self._items):
                raise ValueError("An item with this name already exists.")
            self._items.append(deepcopy(item))

    def replace(self, item):
        with self._lock:
            if any(existing["name"] == item["name"] and existing["id"] != item["id"] for existing in self._items):
                raise ValueError("An item with this name already exists.")
            for index, existing in enumerate(self._items):
                if existing["id"] == item["id"]:
                    self._items[index] = deepcopy(item)
                    return
        raise KeyError(item["id"])

    def reset(self):
        with self._lock:
            self._items = _seed_menu()


class TransactionStore:
    """Completed transactions. `lock` lets services make check-then-save atomic."""

    def __init__(self):
        self.lock = threading.RLock()
        self._transactions = []

    def all(self):
        with self.lock:
            return deepcopy(self._transactions)

    def get(self, transaction_id):
        with self.lock:
            for transaction in self._transactions:
                if transaction["id"] == transaction_id:
                    return deepcopy(transaction)
        return None

    def find_by_checkout(self, checkout_id):
        with self.lock:
            for transaction in self._transactions:
                if transaction["checkoutId"] == checkout_id:
                    return deepcopy(transaction)
        return None

    def next_sequence(self, day_stamp):
        """Next running number for BL-<day_stamp>-NNN."""
        prefix = f"BL-{day_stamp}-"
        with self.lock:
            numbers = [int(t["id"].rsplit("-", 1)[1]) for t in self._transactions if t["id"].startswith(prefix)]
        return max(numbers, default=0) + 1

    def add(self, transaction):
        with self.lock:
            self._transactions.append(deepcopy(transaction))
        return transaction

    def reset(self):
        with self.lock:
            self._transactions = []


class UserStore:
    def __init__(self):
        self._users = _seed_users()

    def all(self):
        return deepcopy(self._users)

    def get_by_username(self, username):
        for user in self._users:
            if user["username"] == username:
                return deepcopy(user)
        return None

    def reset(self):
        self._users = _seed_users()


menu = MenuStore()
transactions = TransactionStore()
users = UserStore()


def reset():
    """Convenience for test setUp(): restore all three stores to their seed state."""
    menu.reset()
    transactions.reset()
    users.reset()
