# Bayleaf Canteen POS

## Run locally on Windows

Use PowerShell in the folder containing manage.py. Use Python 3.11 or 3.12, MySQL Server 8.0.16+ and the MySQL command-line client or Workbench. Django serves the HTML, JavaScript, CSS, and JSON API from the same origin. Opening the HTML directly or using Live Server bypasses the Django page bootstrap, session and API.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:DB_HOST = '127.0.0.1'
$env:DB_PORT = '3306'
$env:DB_NAME = 'canteen_pos'
$env:DB_USER = 'root'
$env:DB_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'MySQL password' -AsSecureString)).Password
```

If Python is installed without the Windows launcher, replace `py -3.11` with the path to your Python executable. Use the MySQL account configured on your machine. These environment settings apply to this PowerShell session.

### Choose one database setup

**A. Empty database, managed by Django**

```powershell
mysql -h $env:DB_HOST -P $env:DB_PORT -u $env:DB_USER -p -e "CREATE DATABASE IF NOT EXISTS canteen_pos CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
.\.venv\Scripts\python.exe manage.py migrate
```

**B. Schema from the supplied SQL file**

For a fresh SQL-based installation, run the following import once from the project folder, or execute the file in MySQL Workbench. Skip the import if this script has already been applied. The script selects canteen_pos.

```powershell
mysql --default-character-set=utf8mb4 -h $env:DB_HOST -P $env:DB_PORT -u $env:DB_USER -p -e "source canteen_pos_database.sql"
```

Once all four matching POS tables exist, register the initial schema and run the seed migration. The seed step preserves existing rows with matching keys. A partial or modified schema needs inspection before using this command.

```powershell
.\.venv\Scripts\python.exe manage.py migrate --fake-initial
```

### Start Django

```powershell
.\.venv\Scripts\python.exe manage.py showmigrations pos
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --noreload
```

Open [Bayleaf POS](http://127.0.0.1:8000/). Select the matching login role. The seeded cashier account is `mia.santos` and the admin account is `ana.reyes`. Both use the classroom password `BayleafDemo1!`.

To run the suite, the MySQL account needs permission to create and drop the separate Django test database (normally test_canteen_pos).

```powershell
.\.venv\Scripts\python.exe manage.py test
```

## Integration audit

The ZIP already completed a real sale. Django routes /api/ before the frontend routes. The page view serves the existing HTML with a CSRF cookie and an escaped JSON bootstrap containing the session user, role-appropriate menu and cashier draft. app/script.js resolves fetch URLs relative to the shared script, sends same-origin cookies and adds X-CSRFToken on writes. The login view verifies a stored password hash and creates a role-bearing session. Views enforce roles and methods, and return JSON responses with HTTP error statuses. The client shows a generic error if the server returns a non-JSON error page.

| Action | Django endpoint | Data flow |
|---|---|---|
| Login and logout | POST /api/login/ and /api/logout/ | Username, password and selected role on login. Django checks users, then issues or flushes the session. |
| Browse and maintain menu | GET /api/menu/ and POST /api/admin/menu/, /api/admin/menu/{id}/ or its availability/ child | Admin posts item fields or availability. The ORM reads and writes menu_items. Cashiers receive active items. |
| Order and checkout | POST /api/order/ and GET /api/checkout/ | JavaScript submits item IDs, quantities and selections. Django validates the session draft and computes totals using stored prices or bundle rules. |
| Pay and retrieve receipts | POST /api/payment/, GET /api/transactions/ and GET /api/transactions/{reference}/ | Checkout ID and cash in centavos go to Django. One atomic write creates the header and lines. The API converts stored decimal pesos to centavos. Cashiers see their own history. |
| Dashboard and reports | GET /api/admin/dashboard/ and /api/admin/sales-report/ | Django summarizes persisted sales for the selected period. JavaScript renders the totals and rows. |

The four ORM tables are users, menu_items, transactions and transaction_items. Transaction rows link to a cashier. Receipt lines link to a transaction and optionally to a menu item. The receipt preserves the sale-time price and name. Django also maintains django_migrations. Sign-ins and unpaid drafts use Django's process-local session cache. Restarting the server clears them. Completed sales and the menu persist in MySQL. Some HTML contains sample markup from the design phase. Live controllers populate the screens from Django. Earlier phase documents in docs/ describe historical implementations and validation runs.

### Repairs and verification

| Changed file | Reason |
|---|---|
| pos/views.py and pos/tests/test_api.py | Replaying a completed payment returned the right receipt but erased a subsequent draft. Only the matching checkout is cleared. The extended regression test failed before the fix and passed afterward. |
| app/catalog/script.js and admin/script.js | A committed menu edit could appear unsuccessful if a subsequent menu GET failed. Apply the item from Django's successful write response and render the updated catalog directly. |
| cashier/payment.html and cashier/payment/script.js | The sample payment form was interactive while checkout was loading. Reveal it only after live totals and event handlers are ready. |
| app/script.js | A failed logout request previously redirected as though sign-out succeeded. Keep the current page and show a retry message until logout succeeds. |
| requirements.txt | Include PyMySQL's RSA extra for full MySQL password authentication over non-TLS connections. Verified a fresh caching_sha2_password connection failed without cryptography and succeeded with it. |
| README.md | Replace conflicting launch instructions with the two verified setup paths and this audit. |

Verified on isolated MySQL 8.0.46 using Python 3.12, Django 4.2.30, PyMySQL 1.2.4 and Chrome. The original ZIP remains the restore copy. No tests wrote to the machine's existing MySQL service.

- Normal migrations succeeded on an empty schema. SQL import followed by migrate --fake-initial marked 0001 FAKED and ran 0002 successfully. Compared names, types and nullability for every application column across the two schemas. No differences. Django reported no pending model changes.
- All 24 tests passed before and after repairs. Four Django API tests exercised MySQL. Twenty service tests used the project's fake store. The tests include invalid payment, duplicate receipt prevention, duplicate menu names and role restrictions.
- Chrome exercised the original SQL-import installation on port 8000 and the repaired migration-built installation on port 8001. In each database, an admin created a uniquely named product priced at ₱23.45. A separately signed-in cashier added it, submitted ₱50.00 and retrieved the receipt. Direct SQL joins showed the same product, quantity 1, ₱23.45 total, ₱50.00 tendered and ₱26.55 change.
- On the repaired build, Chrome verified cashier history, admin detail, dashboard, transaction list and daily, weekly and monthly reports. Blocking menu GET after the initial load still allowed a successful product creation to appear. A POST without the CSRF header returned 403. A simulated network failure on logout displayed the retry message, and a second logout succeeded.

### Architecture recommendation and limits

Keep the existing HTML and JSON endpoints. They already support both roles and the interactive cart. This approach requires JavaScript to handle loading, errors and synchronization. Django templates could simplify initial HTML rendering and remove sample markup, but converting these screens would require reworking and retesting the controllers. Interactive ordering would still need browser code. Django REST Framework offers serializers, permission classes and a browsable API if the API grows. None of the verified flows requires that dependency or Django template tags.

The local MySQL credential is machine-specific. The existing service rejected the default blank root password during this audit. Supply the correct password and database permissions before launch. This audit covered classroom use with a single Django process. The application supports cash payments, provides two seeded accounts and has no account-management screen. The classmate's exact launch method and database configuration are unknown.

Dashboard and report figures appear after Django returns sales for the selected period. A dash means the figure is unavailable or still loading. Zero means the request succeeded and returned a zero value.

Known performance limitation: sales summaries load the transaction history and receipt lines before filtering by date in Python. Report requests can take longer as the database grows.
