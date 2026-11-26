"""Tests for pos/services.py. Pure Python: run with `python manage.py test` or
`python -m unittest discover -s pos/tests -t .`"""
import unittest
from datetime import datetime, timezone

from pos import services
from pos.services import ServiceError
from pos.tests import fakes

CASHIER = {"role": "cashier", "username": "mia.santos", "name": "Mia Santos"}
OTHER = {"role": "cashier", "username": "someone.else", "name": "Someone Else"}
ADMIN = {"role": "admin", "username": "ana.reyes", "name": "Ana Reyes"}


def order(cart, **kw):
    return {"version": 1, "cart": cart, **kw}


def paid(cart_items, cash, user=CASHIER, checkout="c1", **kw):
    saved, _ = services.process_order(order(cart_items, **kw))
    saved["checkoutId"] = checkout
    return services.complete_transaction(saved, checkout, cash, user)


class Base(unittest.TestCase):
    def setUp(self):
        services.set_store(fakes)
        fakes.reset()
        self._now = services.now

    def tearDown(self):
        services.now = self._now

    def at(self, iso):
        services.now = lambda: datetime.fromisoformat(iso).astimezone(timezone.utc)


class MenuTests(Base):
    def test_cashier_menu_hides_inactive(self):
        names = [m["name"] for m in services.get_menu_items()]
        self.assertNotIn("Pork Bicol Express", names)
        self.assertIn("Pork Bicol Express", [m["name"] for m in services.get_menu_items(True)])

    def test_create_update_toggle(self):
        item = services.create_menu_item({"name": " Leche Flan ", "category": "Add-ons", "price": 2500})
        self.assertEqual(item["name"], "Leche Flan")
        services.update_menu_item(item["id"], {"name": "Flan", "category": "Add-ons", "price": 2600}, dict(item))
        with self.assertRaises(ServiceError) as ctx:  # stale copy
            services.set_item_availability(item["id"], False, dict(item))
        self.assertEqual(ctx.exception.status, 409)
        fresh = services.get_menu_item(item["id"])
        self.assertFalse(services.set_item_availability(item["id"], False, fresh)["active"])
        with self.assertRaises(ServiceError):
            services.validate_item(item["id"])

    def test_invalid_menu_values(self):
        for bad in ({"name": "", "category": "Rice", "price": 1}, {"name": "x", "category": "Nope", "price": 1},
                    {"name": "x", "category": "Rice", "price": -1}, {"name": "x", "category": "Rice", "price": 1.5},
                    {"name": "x", "category": "Rice", "price": True}):
            with self.assertRaises(ServiceError):
                services.create_menu_item(bad)


class OrderTests(Base):
    def test_totals_match_frontend_example(self):
        # README example: adobo + menudo + 3 steamed rice = 150.00
        cart = [{"kind": "item", "menuId": "adobo", "quantity": 1}, {"kind": "item", "menuId": "menudo", "quantity": 1},
                {"kind": "item", "menuId": "steamed", "quantity": 3}]
        _, summary = services.process_order(order(cart))
        self.assertEqual(summary["totals"], {"subtotal": 15000, "discount": 0, "total": 15000, "count": 5, "lines": 3})
        self.assertEqual([l["subtotal"] for l in summary["lines"]], [5500, 5000, 4500])

    def test_meal_and_discount(self):
        meal = {"kind": "meal", "variant": "U2R1", "components": ["adobo", "menudo", "steamed"], "quantity": 1}
        _, summary = services.process_order(order([meal], discountOn=True))
        self.assertEqual(summary["totals"]["subtotal"], 11000)
        self.assertEqual(summary["totals"]["discount"], 1000)
        self.assertEqual(summary["totals"]["total"], 10000)
        self.assertEqual(summary["totals"]["count"], 3)

    def test_validation_errors(self):
        bad_lines = [
            {"kind": "item", "menuId": "nope", "quantity": 1},
            {"kind": "item", "menuId": "bicol", "quantity": 1},  # inactive
            {"kind": "item", "menuId": "adobo", "quantity": 0},
            {"kind": "item", "menuId": "adobo", "quantity": 1000},
            {"kind": "item", "menuId": "adobo", "quantity": "2"},
            {"kind": "item", "menuId": "adobo"},
            {"kind": "weird", "quantity": 1},
            {"kind": "meal", "variant": "U1R1", "components": ["steamed", "adobo"], "quantity": 1},  # wrong categories
            {"kind": "meal", "variant": "XX", "components": [], "quantity": 1},
        ]
        for line in bad_lines:
            with self.assertRaises(ServiceError, msg=line):
                services.process_order(order([line]))
        with self.assertRaises(ServiceError):
            services.process_order({"version": 2, "cart": []})

    def test_checkout_rejects_empty_and_draft(self):
        with self.assertRaises(ServiceError):
            services.build_checkout(None, "x")
        saved, _ = services.process_order(order([{"kind": "item", "menuId": "adobo", "quantity": 1}],
                                                draft={"variant": "U1R1", "slots": ["adobo", ""]}))
        with self.assertRaises(ServiceError):
            services.build_checkout(saved, "x")

    def test_item_deactivated_after_save_blocks_checkout(self):
        saved, _ = services.process_order(order([{"kind": "item", "menuId": "adobo", "quantity": 1}]))
        services.set_item_availability("adobo", False)
        with self.assertRaises(ServiceError):
            services.build_checkout(saved, "x")


class PaymentTests(Base):
    CART = [{"kind": "item", "menuId": "adobo", "quantity": 1}, {"kind": "item", "menuId": "steamed", "quantity": 1}]  # 7000

    def test_change_and_exact(self):
        self.assertEqual(paid(self.CART, 10000)["change"], 3000)
        self.assertEqual(paid(self.CART, 7000, checkout="c2")["change"], 0)

    def test_rejects_short_and_invalid_cash(self):
        for cash in (6999, -1, 70.0, "7000", None, True, 10**12):
            with self.assertRaises(ServiceError, msg=cash):
                paid(self.CART, cash)
        self.assertEqual(fakes.transactions.all(), [])  # nothing recorded

    def test_duplicate_submission_returns_same_receipt(self):
        first = paid(self.CART, 7000)
        saved, _ = services.process_order(order(self.CART))
        again = services.complete_transaction(None, "c1", 7000, CASHIER)
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(len(fakes.transactions.all()), 1)
        with self.assertRaises(ServiceError) as ctx:
            services.complete_transaction(None, "c1", 7000, OTHER)
        self.assertEqual(ctx.exception.status, 403)

    def test_stale_checkout_id(self):
        saved, _ = services.process_order(order(self.CART))
        saved["checkoutId"] = "mine"
        with self.assertRaises(ServiceError) as ctx:
            services.complete_transaction(saved, "other", 7000, CASHIER)
        self.assertEqual(ctx.exception.status, 409)

    def test_reference_numbers_sequence_per_day(self):
        self.at("2026-11-17T10:00:00+08:00")
        a, b = paid(self.CART, 7000, checkout="a"), paid(self.CART, 7000, checkout="b")
        self.at("2026-11-18T00:30:00+08:00")  # next Manila day although still 16:30 UTC the day before
        c = paid(self.CART, 7000, checkout="c")
        self.assertEqual([a["id"], b["id"], c["id"]], ["BL-20261117-001", "BL-20261117-002", "BL-20261118-001"])
        self.assertNotIn("checkoutId", a)
        self.assertEqual(a["items"][0]["name"], "Chicken Adobo")


class RecordAccessTests(Base):
    def test_cashier_sees_only_own_today(self):
        cart = [{"kind": "item", "menuId": "fried", "quantity": 1}]
        self.at("2026-11-16T10:00:00+08:00")
        old = paid(cart, 2000, checkout="old")
        self.at("2026-11-17T10:00:00+08:00")
        mine = paid(cart, 2000, checkout="mine")
        theirs = paid(cart, 2000, user=OTHER, checkout="theirs")
        self.assertEqual([t["id"] for t in services.get_transaction_records(CASHIER)], [mine["id"]])
        self.assertEqual(len(services.get_transaction_records(ADMIN)), 3)
        self.assertEqual(services.get_transaction(CASHIER, mine["id"])["id"], mine["id"])
        for t in (old, theirs):
            with self.assertRaises(ServiceError) as ctx:
                services.get_transaction(CASHIER, t["id"])
            self.assertEqual(ctx.exception.status, 403)
        with self.assertRaises(ServiceError) as ctx:
            services.get_transaction(ADMIN, "BL-nope")
        self.assertEqual(ctx.exception.status, 404)


class ReportTests(Base):
    def setUp(self):
        super().setUp()
        cart = [{"kind": "item", "menuId": "adobo", "quantity": 2}]  # 11000
        for iso, discount in (("2026-11-15T09:00:00+08:00", False), ("2026-11-17T09:00:00+08:00", True),
                              ("2026-11-17T15:00:00+08:00", False), ("2026-11-23T09:00:00+08:00", False),
                              ("2026-12-01T00:10:00+08:00", False)):
            self.at(iso)
            paid(cart, 20000, checkout=iso, discountOn=discount)
        self.at("2026-11-17T20:00:00+08:00")

    def test_daily(self):
        r = services.get_daily_sales("2026-11-17")
        self.assertEqual((r["count"], r["gross"], r["discount"], r["net"], r["average"]), (2, 22000, 1000, 21000, 10500))
        self.assertEqual(len(r["buckets"]), 1)

    def test_weekly_is_sunday_to_saturday(self):
        r = services.get_weekly_sales("2026-11-17")  # Tuesday
        self.assertEqual((r["start"], r["end"]), ("2026-11-15", "2026-11-21"))
        self.assertEqual(r["count"], 3)
        self.assertEqual([b["count"] for b in r["buckets"]], [1, 0, 2, 0, 0, 0, 0])

    def test_monthly_buckets(self):
        r = services.get_monthly_sales("2026-11-05")
        self.assertEqual((r["start"], r["end"], r["count"]), ("2026-11-01", "2026-11-30", 4))
        self.assertEqual([(b["start"][-2:], b["end"][-2:], b["count"]) for b in r["buckets"]],
                         [("01", "07", 0), ("08", "14", 0), ("15", "21", 3), ("22", "30", 1)])
        self.assertEqual(services.get_monthly_sales("2026-02-10")["end"], "2026-02-28")

    def test_custom_and_validation(self):
        r = services.get_sales_summary("custom", start="2026-11-15", end="2026-12-01")
        self.assertEqual(r["count"], 5)
        for args in (("custom", None, "2026-11-20", "2026-11-15"), ("daily", "2026-02-30"), ("daily", None), ("yearly", "2026-11-01")):
            with self.assertRaises(ServiceError, msg=args):
                services.get_sales_summary(*args)

    def test_dashboard_recent(self):
        r = services.get_dashboard_data("monthly", "2026-11-17")
        self.assertEqual(len(r["recent"]), 4)
        self.assertNotIn("transactions", r)
        self.assertGreater(r["recent"][0]["createdAt"], r["recent"][1]["createdAt"])


class AuthTests(Base):
    def test_login_states(self):
        self.assertEqual(services.authenticate("admin", "ana.reyes", "BayleafDemo1!")["role"], "admin")
        cases = [("cashier", "ana.reyes", "BayleafDemo1!", "incorrect-username"),
                 ("cashier", "mia.santos", "wrong", "incorrect-password"),
                 ("cashier", "x", "y", "invalid-credentials"), ("cashier", "", "", "empty-fields")]
        for role, u, p, state in cases:
            with self.assertRaises(ServiceError) as ctx:
                services.authenticate(role, u, p)
            self.assertEqual(ctx.exception.extra["state"], state)
        with self.assertRaises(ServiceError):
            services.authenticate("root", "a", "b")


if __name__ == "__main__":
    unittest.main()
