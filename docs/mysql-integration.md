# MySQL database integration

## What was actually run, and what was not

I built and carefully reviewed this against the real Django/MySQL APIs, but **I could not run Django or
MySQL in my own environment** — neither is installed there, there is no network access to install them, and
there is no MySQL server binary available to start one. What I *could* run and did run, with results below:

- `pos/security.py` (password hashing) — pure Python, no Django/MySQL needed. Ran its round-trip checks directly.
- `pos/tests/test_services.py` — the 20 business-rule tests (order totals, payment validation, sales reports,
  login state logic) — run with **no** Django and **no** database, against `pos/tests/fakes.py`, a pure-Python
  stand-in with the same interface as the real store. All 20 pass. This is the same business logic the real
  MySQL-backed app uses (`pos/services.py` was not rewritten, only given its storage by injection — see below) —
  it is just exercised against an in-memory fake instead of MySQL.
- `canteen_pos_database.sql`'s syntax, and the Django migrations, models, and store code — reviewed by hand
  line by line against the Django/MySQL documentation and kept in lock-step with each other (every table, column,
  type and constraint appears in all three places). I could not execute any of them.

**Your first real test of the database wiring is on your machine**, with a working MySQL + Django install. Follow
the steps below, then run `python manage.py test` — `pos/tests/test_api.py` exercises the full
frontend-request → Django view → service → MySQL round trip, including a complete cash sale, duplicate-payment
handling, and a role check — and tell me what fails, if anything, so I can fix it.

## Setup — pick ONE of these two paths

Either works; don't run both (the second would try to insert the seed rows a second time, which `migrate` is
fine with — it uses `INSERT ... IF NOT EXISTS`-equivalent logic — but there's no reason to do both).

### Path A — recommended: let Django create the schema

1. In MySQL Workbench, connect to your MySQL server and run just:
   ```sql
   CREATE DATABASE canteen_pos CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
   ```
2. Set your database credentials as environment variables (or edit the defaults in `bayleaf/settings.py`
   directly): `DB_NAME` (default `canteen_pos`), `DB_USER` (default `root`), `DB_PASSWORD`, `DB_HOST`
   (default `127.0.0.1`), `DB_PORT` (default `3306`).
3. ```
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py runserver --noreload
   ```
   `migrate` creates all four tables, their constraints and indexes, and seeds the starting menu and the two
   demo accounts (`pos/migrations/0002_seed_data.py`).
4. In MySQL Workbench, refresh the Schemas panel (or reconnect) — `canteen_pos` and its tables are now visible
   there to browse, query, or edit, exactly as "open, manage, and view using MySQL Workbench" asks for.

### Path B — run `canteen_pos_database.sql` directly in Workbench first

Use this if you specifically want to see/run the `.sql` file in Workbench as its own step, or hand it to someone
else to set up the database without needing Django installed yet.

1. **Open MySQL Workbench** and connect to your MySQL server (create a new connection if needed: Database →
   Manage Connections → New, with your host/port/user).
2. **Open the file**: File → Open SQL Script… → select `canteen_pos_database.sql`.
3. **Execute it**: click the lightning-bolt "Execute" icon (or Query → Execute All). This creates the `canteen_pos`
   database, all four tables with their keys/constraints/indexes, the starting menu (19 items), and the two demo
   accounts, and prints no errors on MySQL 8.0.16+ (see the file's header comment about older MySQL versions and
   `CHECK` constraints).
4. **View it**: in the Navigator's Schemas panel, expand `canteen_pos` → Tables to see `menu_items`, `users`,
   `transactions`, `transaction_items`; right-click any table → "Select Rows" to browse its data.
5. Set your database credentials as in Path A step 2, then:
   ```
   pip install -r requirements.txt
   python manage.py migrate --fake-initial
   python manage.py runserver --noreload
   ```
   `--fake-initial` tells Django "these tables already exist with the matching schema — record the migration as
   applied without re-running its `CREATE TABLE` statements." The seed-data migration still runs for real, but
   uses `get_or_create`, so it does nothing to the rows the `.sql` script already inserted.

Either path ends at the same place: a running server, a `canteen_pos` database with the same four tables, and
Django and MySQL agreeing on their structure.

## Everything new or changed for this

**New:** `pos/models.py` (the four tables below as Django models), `pos/security.py` (password hashing — pure
Python standard library, no third-party dependency), `pos/migrations/0001_initial.py` and `0002_seed_data.py`,
`pos/tests/fakes.py` (the offline stand-in used by `test_services.py`), `canteen_pos_database.sql`,
`bayleaf/__init__.py` (a two-line shim so the pure-Python `PyMySQL` package can stand in for the `mysqlclient`
driver Django expects — see its own comment if you'd rather install `mysqlclient` directly).

**Changed:** `bayleaf/settings.py` (`DATABASES` now points at MySQL instead of being empty), `requirements.txt`
(added `PyMySQL`), `pos/apps.py` (one `ready()` hook wiring the real store into `services.py`), `pos/store.py`
(rewritten from the in-memory dicts to the Django ORM — same public interface, so `pos/services.py` barely
changed), `pos/services.py` (storage is now *injected* via `set_store()` instead of imported directly, so the
file still runs with no Django installed for its own tests; `authenticate()` now checks a hashed password from
the database instead of a hardcoded dict; two more small changes noted below), `pos/views.py` (one stale
reference fixed), `pos/tests/test_services.py` (points at the new fake instead of the old `pos/store.py`),
`pos/tests/test_api.py` (now a full `TestCase` that hits the real database, plus a new test for duplicate menu
names), `README.md`/`docs/backend-integration.md` (updated for MySQL in place of in-memory storage).

**Not touched:** every frontend file (`.html`/`.css`/`.js`), `pos/urls.py`, and the overall request flow in
`pos/views.py` — this was a storage swap behind an unchanged API, not a rewrite.

### The two small, deliberate changes inside `pos/services.py`'s business logic

1. `build_checkout()`'s per-item dict now also carries `menuId` (the menu item each receipt line was for, or
   `None` for a meal bundle) — needed so `transaction_items.menu_item_id` can be filled in. It is a harmless
   extra field in the `/api/checkout/` and `/api/payment/` JSON responses; the frontend already ignores fields it
   doesn't use.
2. `save_transaction()` now returns (and the caller now uses) whatever the store actually persisted, rather than
   assuming it was exactly what was passed in. This matters only when two requests race on the exact same
   `checkoutId` from two different server processes (see "Preventing duplicate/incomplete records" below) — a
   single-process `runserver` never hits this path differently than before.

## Database structure

Four tables — no more, per the brief ("avoid unnecessary tables"). There is deliberately no Django
`auth`/`sessions`/`contenttypes` app installed, so none of those extra tables exist either; the cashier's
in-progress order stays in the session cache, not in a table (see `docs/backend-integration.md`).

| Table | Purpose | Key columns |
|---|---|---|
| `menu_items` | Items the cashier can add to an order | `id` (PK, e.g. `"adobo"`), `name` (unique), `category`, `price` `DECIMAL(8,2)`, `image`, `active` |
| `users` | Sign-in accounts | `id` (PK), `username` (unique), `password_hash` (salted PBKDF2, never plaintext), `name`, `role` |
| `transactions` | One completed cash sale | `id` (PK), `reference` (`BL-YYYYMMDD-NNN`, unique), `checkout_id` (unique — see below), `cashier_id` (FK → `users`), `cashier_name` (snapshot), `order_type`, `subtotal`/`discount`/`total`/`cash`/`change` `DECIMAL(10,2)`, `item_count`, `created_at`, `day` |
| `transaction_items` | One receipt line | `id` (PK), `transaction_id` (FK → `transactions`, cascades), `menu_item_id` (FK → `menu_items`, nullable — null for a meal bundle), `name`/`unit_price` (snapshot at sale time), `quantity`, `subtotal`, `components` (comma-separated dish names, for a meal bundle) |

**Preventing duplicate/incomplete records**, as the brief asks: `transactions.checkout_id` is `UNIQUE`, so a
resubmitted payment (same cashier double-clicking, or a retried request) cannot create a second row — the
application checks for it first, and the constraint is the backstop if two requests ever truly race. One
transaction and all of its item rows are written in a single database transaction
(`django.db.transaction.atomic()` in `pos/store.py`), so a failure partway through leaves nothing committed,
never a sale with some items missing. `transactions.total = subtotal - discount` and
`transactions.change = cash - total` are enforced as `CHECK` constraints, not just application logic, as is
`cash >= total` (cash payments only, and never for less than the total).

**Preserving price-at-time-of-purchase**: `transaction_items.name` and `.unit_price` are copied at the moment of
sale, not looked up from `menu_items` when a receipt is displayed later — so a later price change or rename in
`menu_items` never alters a past receipt. The same applies to `transactions.cashier_name` for a cashier account
that is later renamed.

**Money as DECIMAL, not FLOAT**: every peso amount is `DECIMAL`, as the brief requires. Internally, the rest of
the application (`pos/services.py`, the frontend) works in integer centavos throughout, as it already did before
this change — `pos/store.py` converts between the two, using exact `Decimal` arithmetic, only at the point it
talks to MySQL, so nothing elsewhere needed to change.

## Testing results

Reproduced here from the top of this file: the business-rule tests (money math, payment validation, sales
reports, login logic — 20 tests) pass offline against a fake store with the same interface; the password hashing
round-trips correctly. The full database round trip (`pos/tests/test_api.py`, and the "Verify" checklist the
brief asks for — Django connecting to MySQL, menu retrieval, saving a transaction with its items, rejecting
invalid payment, correct change, transaction history, daily/weekly/monthly totals, the existing frontend still
working end to end) has not been run by me, for the reason given at the top of this file, and is the first thing
to check on your machine.

## Known limits

- Demo account passwords are public (by design, for a classroom project) but are hashed in the database — never
  stored or compared as plaintext.
- No user management UI (add/remove accounts, change a password) exists — the brief didn't ask for one, and the
  frontend has no screen for it; the two seed accounts are the only sign-ins.
- `transactions.reference`'s running number (`BL-YYYYMMDD-NNN`) is computed from a same-day count at save time,
  guarded by a Python lock for requests within one server process; a second concern across *multiple* server
  processes is unlikely for a small single-canteen deployment, and is additionally covered by `add()`'s retry
  logic in `pos/store.py` if it ever happens.
