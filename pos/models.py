"""Django ORM models backing the MySQL database.

Mirrors `canteen_pos_database.sql` table-for-table (see that file's header
for how the two are kept in sync). Deliberately minimal: only the four
tables the project needs (menu_items, users, transactions, transaction_items).
`django.contrib.auth`/`sessions`/`contenttypes` are NOT installed, so no
extra tables are created beyond these.

Money is stored as DECIMAL(8,2)/(10,2) pesos, as the brief requires, even
though the rest of the application (pos/services.py, the frontend) works in
integer centavos throughout; pos/store.py converts at the boundary (see its
`_pesos`/`_centavos` helpers) so no other file needs to know about pesos.
"""
from django.db import models

CATEGORY_CHOICES = [("Ulam", "Ulam"), ("Gulay", "Gulay"), ("Rice", "Rice"), ("Add-ons", "Add-ons")]
ROLE_CHOICES = [("cashier", "Cashier"), ("admin", "Admin")]
ORDER_TYPE_CHOICES = [("Dine-in", "Dine-in"), ("Takeout", "Takeout")]


class MenuItem(models.Model):
    # The existing frontend/backend already address items by a short string id
    # ("adobo", "menu-<uuid>"); keeping that as the primary key avoids touching
    # every call site that passes a menu item id around.
    id = models.CharField(max_length=40, primary_key=True)
    name = models.CharField(max_length=80, unique=True)
    category = models.CharField(max_length=10, choices=CATEGORY_CHOICES)
    price = models.DecimalField(max_digits=8, decimal_places=2)
    image = models.CharField(max_length=40, null=True, blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        db_table = "menu_items"
        constraints = [
            models.CheckConstraint(check=models.Q(price__gte=0), name="menu_items_price_nonnegative"),
            models.CheckConstraint(check=models.Q(category__in=[c for c, _ in CATEGORY_CHOICES]), name="menu_items_category_valid"),
        ]

    def __str__(self):
        return self.name


class User(models.Model):
    """A sign-in account. Only `cashier` and `admin` roles exist in this project."""
    username = models.CharField(max_length=40, unique=True)
    password_hash = models.CharField(max_length=128)  # pos.security encoded hash; never a plaintext password
    name = models.CharField(max_length=80)
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)

    class Meta:
        db_table = "users"
        constraints = [models.CheckConstraint(check=models.Q(role__in=[r for r, _ in ROLE_CHOICES]), name="users_role_valid")]

    def __str__(self):
        return self.username


class Transaction(models.Model):
    """One completed cash sale. `reference` is the human-readable BL-YYYYMMDD-NNN number."""
    reference = models.CharField(max_length=20, unique=True)
    checkout_id = models.CharField(max_length=64, unique=True)  # makes payment submission idempotent
    cashier = models.ForeignKey(User, on_delete=models.PROTECT, related_name="transactions")
    cashier_name = models.CharField(max_length=80)  # snapshot: survives a later rename of the account
    order_type = models.CharField(max_length=10, choices=ORDER_TYPE_CHOICES)
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    cash = models.DecimalField(max_digits=10, decimal_places=2)
    change = models.DecimalField(max_digits=10, decimal_places=2)
    item_count = models.PositiveIntegerField()
    created_at = models.DateTimeField()
    day = models.DateField(db_index=True)  # Asia/Manila calendar day, for the daily/weekly/monthly reports

    class Meta:
        db_table = "transactions"
        indexes = [models.Index(fields=["day"], name="transactions_day_idx")]
        constraints = [
            models.CheckConstraint(check=models.Q(order_type__in=[t for t, _ in ORDER_TYPE_CHOICES]), name="transactions_order_type_valid"),
            models.CheckConstraint(check=models.Q(subtotal__gte=0), name="transactions_subtotal_nonnegative"),
            models.CheckConstraint(check=models.Q(discount__gte=0), name="transactions_discount_nonnegative"),
            models.CheckConstraint(check=models.Q(total__gte=0), name="transactions_total_nonnegative"),
            models.CheckConstraint(check=models.Q(cash__gte=models.F("total")), name="transactions_cash_covers_total"),
            models.CheckConstraint(check=models.Q(total=models.F("subtotal") - models.F("discount")), name="transactions_total_matches_subtotal_minus_discount"),
            models.CheckConstraint(check=models.Q(change=models.F("cash") - models.F("total")), name="transactions_change_matches_cash_minus_total"),
        ]

    def __str__(self):
        return self.reference


class TransactionItem(models.Model):
    """One line of a receipt: a menu item or a meal bundle, at the price charged at the time."""
    transaction = models.ForeignKey(Transaction, on_delete=models.CASCADE, related_name="items")
    # Null for a meal bundle line, which maps to several menu items, not one.
    menu_item = models.ForeignKey(MenuItem, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    name = models.CharField(max_length=120)  # snapshot: survives a later rename/removal of the menu item
    unit_price = models.DecimalField(max_digits=8, decimal_places=2)
    quantity = models.PositiveIntegerField()
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    # Comma-separated included dish names for a meal bundle; empty for a single item. Display-only.
    components = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "transaction_items"
        constraints = [
            models.CheckConstraint(check=models.Q(quantity__gte=1), name="transaction_items_quantity_positive"),
            models.CheckConstraint(check=models.Q(unit_price__gte=0), name="transaction_items_unit_price_nonnegative"),
        ]

    def __str__(self):
        return f"{self.quantity} x {self.name}"
