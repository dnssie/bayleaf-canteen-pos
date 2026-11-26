# Django backend integration

The existing HTML/CSS/JS frontend is served by Django and talks to it with the Fetch API. Menu items, user
accounts and completed transactions are stored in **MySQL** — see docs/mysql-integration.md for setting that up;
this file covers the Django ⟷ frontend wiring, which is unchanged by that move.

> The cashier's unpaid working order (the cart in progress) still lives only in Django's in-memory session cache,
> not in MySQL — it is UI state, not a sale, and keeping it out of the database avoids an unnecessary table. It is
> lost if the server restarts mid-order; a completed, paid transaction is in MySQL and is not affected by a restart.

## Run

```
pip install -r requirements.txt
# set up MySQL first — see docs/mysql-integration.md — then:
python manage.py migrate --fake-initial   # or `migrate` alone if you did not import the .sql file
python manage.py runserver --noreload
```
Open http://127.0.0.1:8000/ . Demo accounts: cashier `mia.santos`, admin `ana.reyes`, both `BayleafDemo1!`.
Tests: `python manage.py test` (needs the MySQL connection; also seeds/rolls back a throwaway test database) —
the business-rule tests additionally run with no Django or database at all: `python -m unittest discover -s pos/tests -t . -p test_services.py`.
Settings are development-only (`DEBUG`, a placeholder `SECRET_KEY`); set `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` otherwise.

## Layout
- `manage.py`, `bayleaf/` (settings, urls, wsgi), `pos/` (`views.py` thin HTTP layer, `services.py` all business rules, `models.py`/`store.py` MySQL via the Django ORM, `security.py` password hashing, `migrations/`, `urls.py`, `tests/`).
- Frontend files keep their folders and relative links; Django serves pages at the same paths (`/cashier/take-order.html`, `/app/script.js`). Only whitelisted folders/extensions are served (not `docs/`, `.py`, README).
- Each page gets a `<script id="bayleaf-boot">` JSON block injected (signed-in user, menu, saved order) so existing synchronous code keeps working. Pages under `/cashier/` and `/admin/` redirect when the session role does not match — enforced server-side.
- Sessions: Django cache sessions (local memory), CSRF via `csrftoken` cookie + `X-CSRFToken` header. Each browser session has its own unpaid order.
- Money is integer centavos everywhere, as in the original frontend.

## Frontend → Django map
| Frontend function (file) | Endpoint | Django view → service |
|---|---|---|
| `BayleafDemo.signIn` (app/script.js, login/script.js form submit) | POST `/api/login/` | `login` → `authenticate` |
| `BayleafDemo.logout` (Log out links) | POST `/api/logout/` | `logout` |
| `BayleafCatalogData.load/listMenu` (app/catalog; cashier menu grid, admin menu table) | page boot + GET `/api/menu/` | `menu_list` → `get_menu_items` |
| *(available)* | GET `/api/menu/<id>/` | `menu_detail` → `get_menu_item` |
| `BayleafCatalogData.saveItem` (admin Add/Edit item) | POST `/api/admin/menu/`, `/api/admin/menu/<id>/` | `admin_menu_create/update` → `create_menu_item`, `update_menu_item`, `validate_menu_values` |
| `BayleafCatalogData.setAvailability` (Activate/Deactivate) | POST `/api/admin/menu/<id>/availability/` | `admin_menu_availability` → `set_item_availability` |
| `BayleafDemo.saveOrder` ← `persist()` in cashier/script.js (add/qty/remove/meal/discount/order type) | POST `/api/order/` | `order_get_or_save` → `process_order`, `validate_item`, `validate_quantity`, `calculate_subtotal`, `calculate_total` |
| Clear order button → `BayleafDemo.clearOrder` | POST `/api/order/clear/` | `order_clear` |
| page load order restore | boot data / GET `/api/order/` | `order_get_or_save` |
| Proceed to payment → `flushOrder`; `BayleafCashierData.getCheckout` | GET `/api/checkout/` | `checkout` → `build_checkout` |
| Confirm payment → `BayleafCashierData.completeCash` | POST `/api/payment/` | `payment` → `complete_transaction`, `validate_payment`, `calculate_change`, `save_transaction` |
| Cashier history, receipt, order details → `listTransactions/getTransaction` | GET `/api/transactions/`, `/api/transactions/<id>/` | `transaction_list/detail` → `get_transaction_records`, `get_transaction` |
| Admin transactions & details | same two endpoints (admin sees all) | same |
| Admin Dashboard → `BayleafAdminData.report` | GET `/api/admin/dashboard/?period=…` | `admin_dashboard` → `get_dashboard_data` |
| Admin Daily/Weekly/Monthly reports → `report` | GET `/api/admin/sales-report/?period=…&anchor=…` | `admin_sales_report` → `get_daily/weekly/monthly_sales`, `get_sales_summary` |

Frontend-only (no backend needed): menu search/category filters, date pickers and presets, printing, CSV export (built from report data returned by Django), clocks, meal-builder UI state.
Order totals appear instantly from the existing local arithmetic and are then replaced by the figures Django returns; payment and receipts use only Django's values.

## Business rules enforced in Django
Cash only; cash ≥ total; change = cash − total; a checkout id makes payment idempotent (double-click/replay returns the same receipt, never a second transaction); empty orders, unfinished meal builders, inactive/unknown items, bad quantities (1–999) and bad cash values are rejected; reference numbers `BL-YYYYMMDD-NNN` (Asia/Manila day). Cashiers see only their own transactions from today; admins see all and the summaries. Weekly = Sunday–Saturday.

## Changes to existing frontend files
`app/script.js`, `app/catalog/script.js`, `cashier/data/script.js`, `admin/data/script.js`, `login/script.js` (adapter internals replaced by Fetch calls); `cashier/script.js` (show Django's totals, wait for save before payment, Clear button calls backend); `admin/script.js` (refresh on `bayleaf:data-changed` instead of localStorage `storage` events); the four login pages (`method="get"` → `"post"` so a password can never end up in a URL if JS fails). No layout, CSS, or design changes. The move to MySQL (docs/mysql-integration.md) touched only backend files — none of the frontend files above changed again for it; the Fetch calls and JSON shapes they rely on are unchanged.

## Known limits / not done
- Demo passwords are public (documented, not secret) but are hashed in the database (see docs/mysql-integration.md); there is no rate limiting on login attempts.
- Cashiers can no longer browse past days (by design: same-day only); the history date filter therefore only ever shows today.
- Caps I added as sanity limits: quantity 999, 100 lines per order, price ≤ ₱100,000, cash ≤ ₱1,000,000.
- The old built-in sample menu constant in `cashier/script.js` is now ignored (Django's menu is used).
- Menu and transactions are shared by all sessions (that is the point of a real database); admin menu changes reach an open Cashier tab when it regains focus, not live.
