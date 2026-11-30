"""API tests using Django's test client, run: python manage.py test

Unlike pos/tests/test_services.py, this file exercises the real MySQL-backed
pos/store.py (through the full view -> service -> store stack), so it needs
Django and a MySQL connection the test runner is allowed to create a
throwaway test database on (Django's TestCase wraps each test in a
transaction it rolls back, so the seed data from pos/migrations/0002_seed_data.py
is back in place at the start of every test).
"""
import json

from django.test import Client, TestCase

# Known seed accounts (pos/migrations/0002_seed_data.py); both use this password.
DEMO_LOGIN = {"cashier": "mia.santos", "admin": "ana.reyes"}
DEMO_PASSWORD = "BayleafDemo1!"


class ApiTests(TestCase):
    def setUp(self):
        self.c = Client(enforce_csrf_checks=False)

    def post(self, path, data, client=None):
        return (client or self.c).post(path, json.dumps(data), content_type="application/json")

    def login(self, role="cashier"):
        r = self.post("/api/login/", {"role": role, "username": DEMO_LOGIN[role], "password": DEMO_PASSWORD})
        self.assertEqual(r.status_code, 200)

    def test_requires_login_and_role(self):
        self.assertEqual(self.c.get("/api/menu/").status_code, 401)
        self.login("cashier")
        self.assertEqual(self.c.get("/api/admin/sales-report/?period=daily&anchor=2026-11-18").status_code, 403)
        self.assertEqual(self.c.get("/api/nope/").status_code, 404)

    def test_full_cash_sale(self):
        self.login()
        cart = {"version": 1, "cart": [{"kind": "item", "menuId": "adobo", "quantity": 2}]}
        self.assertEqual(self.post("/api/order/", cart).json()["totals"]["total"], 11000)
        checkout = self.c.get("/api/checkout/").json()
        short = self.post("/api/payment/", {"checkoutId": checkout["checkoutId"], "cash": 5000})
        self.assertEqual(short.status_code, 400)
        paid = self.post("/api/payment/", {"checkoutId": checkout["checkoutId"], "cash": 12000}).json()["transaction"]
        self.assertEqual(paid["change"], 1000)
        next_cart = {"version": 1, "cart": [{"kind": "item", "menuId": "adobo", "quantity": 1}]}
        self.assertEqual(self.post("/api/order/", next_cart).status_code, 200)
        again = self.post("/api/payment/", {"checkoutId": checkout["checkoutId"], "cash": 12000}).json()["transaction"]
        self.assertEqual(again["id"], paid["id"])
        self.assertEqual(self.c.get("/api/order/").json()["order"]["cart"][0]["quantity"], 1)
        self.assertEqual(len(self.c.get("/api/transactions/").json()["transactions"]), 1)

    def test_pages_are_role_guarded(self):
        self.assertEqual(self.c.get("/cashier/take-order.html").status_code, 302)
        self.login("admin")
        self.assertEqual(self.c.get("/cashier/take-order.html").status_code, 302)
        self.assertEqual(self.c.get("/admin/dashboard.html").status_code, 200)
        self.assertEqual(self.c.get("/docs/mysql-integration.md").status_code, 404)

    def test_menu_item_name_must_be_unique(self):
        self.login("admin")
        existing = self.c.get("/api/menu/").json()["items"][0]["name"]
        response = self.post("/api/admin/menu/", {"name": existing, "category": "Add-ons", "price": 1000})
        self.assertEqual(response.status_code, 409)
