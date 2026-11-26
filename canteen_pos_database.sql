-- =============================================================================
-- Bayleaf Canteen POS — MySQL database
-- =============================================================================
-- Open this file in MySQL Workbench and execute it to create the database,
-- its four tables, their constraints, and the starting menu and demo accounts.
-- See docs/mysql-integration.md for step-by-step Workbench instructions and
-- for how this script relates to the Django migrations in pos/migrations/
-- (0001_initial.py creates the identical schema below; 0002_seed_data.py
-- inserts the identical seed rows below — the two are kept in lock-step by
-- hand, since this project's environment has no Django installed to
-- generate migrations automatically. Run ONE of the two to create the
-- schema — this script in Workbench, OR `python manage.py migrate` — not
-- both; see the docs file for the two supported setups).
--
-- Requires MySQL 8.0.16 or newer for the CHECK constraints below to be
-- enforced (earlier MySQL/MariaDB versions parse them but do not enforce
-- them — the application's own validation in pos/services.py still applies
-- either way, so this only affects a second line of defense at the DB level).
-- =============================================================================

CREATE DATABASE IF NOT EXISTS canteen_pos
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE canteen_pos;

-- -----------------------------------------------------------------------------
-- menu_items — the food/rice/add-on items the cashier can add to an order.
-- -----------------------------------------------------------------------------
CREATE TABLE menu_items (
    id       VARCHAR(40)  NOT NULL PRIMARY KEY,   -- e.g. "adobo"; admin-added items get "menu-<uuid>"
    name     VARCHAR(80)  NOT NULL UNIQUE,
    category VARCHAR(10)  NOT NULL,               -- 'Ulam' | 'Gulay' | 'Rice' | 'Add-ons'
    price    DECIMAL(8,2) NOT NULL,                -- pesos; the application works in centavos internally
    image    VARCHAR(40)  NULL,
    active   BOOLEAN      NOT NULL DEFAULT TRUE,
    CONSTRAINT menu_items_category_valid CHECK (category IN ('Ulam', 'Gulay', 'Rice', 'Add-ons')),
    CONSTRAINT menu_items_price_nonnegative CHECK (price >= 0)
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- users — sign-in accounts. Only 'cashier' and 'admin' roles exist in this
-- project. password_hash is a salted PBKDF2-HMAC-SHA256 hash produced by
-- pos/security.py — never a plaintext password.
-- -----------------------------------------------------------------------------
CREATE TABLE users (
    id            BIGINT       NOT NULL AUTO_INCREMENT PRIMARY KEY,
    username      VARCHAR(40)  NOT NULL UNIQUE,
    password_hash VARCHAR(128) NOT NULL,
    name          VARCHAR(80)  NOT NULL,
    role          VARCHAR(10)  NOT NULL,
    CONSTRAINT users_role_valid CHECK (role IN ('cashier', 'admin'))
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- transactions — one completed CASH sale. `reference` is the human-readable
-- BL-YYYYMMDD-NNN receipt number; `checkout_id` makes a resubmitted payment
-- idempotent (a UNIQUE violation on it means "already recorded", not an error).
-- cashier_name is a snapshot, so a receipt still reads correctly even if the
-- account is later renamed.
-- -----------------------------------------------------------------------------
CREATE TABLE transactions (
    id          BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    reference   VARCHAR(20)   NOT NULL UNIQUE,
    checkout_id VARCHAR(64)   NOT NULL UNIQUE,
    cashier_id  BIGINT        NOT NULL,
    cashier_name VARCHAR(80)  NOT NULL,
    order_type  VARCHAR(10)   NOT NULL,            -- 'Dine-in' | 'Takeout'
    subtotal    DECIMAL(10,2) NOT NULL,
    discount    DECIMAL(10,2) NOT NULL DEFAULT 0,
    total       DECIMAL(10,2) NOT NULL,
    cash        DECIMAL(10,2) NOT NULL,             -- cash received (CASH payments only)
    `change`    DECIMAL(10,2) NOT NULL,
    item_count  INT UNSIGNED  NOT NULL,
    created_at  DATETIME(6)   NOT NULL,
    `day`       DATE          NOT NULL,              -- Asia/Manila calendar day, for the sales reports
    CONSTRAINT transactions_cashier_fk FOREIGN KEY (cashier_id) REFERENCES users (id)
        ON DELETE RESTRICT,                          -- a cashier with recorded sales cannot be removed
    CONSTRAINT transactions_order_type_valid CHECK (order_type IN ('Dine-in', 'Takeout')),
    CONSTRAINT transactions_subtotal_nonnegative CHECK (subtotal >= 0),
    CONSTRAINT transactions_discount_nonnegative CHECK (discount >= 0),
    CONSTRAINT transactions_total_nonnegative CHECK (total >= 0),
    CONSTRAINT transactions_cash_covers_total CHECK (cash >= total),               -- cash payments only
    CONSTRAINT transactions_total_matches_subtotal_minus_discount CHECK (total = subtotal - discount),
    CONSTRAINT transactions_change_matches_cash_minus_total CHECK (`change` = cash - total)
) ENGINE=InnoDB;

CREATE INDEX transactions_day_idx ON transactions (`day`);

-- -----------------------------------------------------------------------------
-- transaction_items — one receipt line: a single menu item, or a meal bundle
-- (menu_item_id is NULL for a bundle, which maps to several menu items, not
-- one; `components` then names the included dishes, comma-separated, for
-- display only). name/unit_price are a snapshot at the time of sale, so a
-- later menu edit or removal never changes a past receipt.
-- -----------------------------------------------------------------------------
CREATE TABLE transaction_items (
    id             BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    transaction_id BIGINT        NOT NULL,
    menu_item_id   VARCHAR(40)   NULL,
    name           VARCHAR(120)  NOT NULL,
    unit_price     DECIMAL(8,2)  NOT NULL,
    quantity       INT UNSIGNED  NOT NULL,
    subtotal       DECIMAL(10,2) NOT NULL,
    components     VARCHAR(255)  NOT NULL DEFAULT '',
    CONSTRAINT transaction_items_transaction_fk FOREIGN KEY (transaction_id) REFERENCES transactions (id)
        ON DELETE CASCADE,
    CONSTRAINT transaction_items_menu_item_fk FOREIGN KEY (menu_item_id) REFERENCES menu_items (id)
        ON DELETE SET NULL,
    CONSTRAINT transaction_items_quantity_positive CHECK (quantity >= 1),
    CONSTRAINT transaction_items_unit_price_nonnegative CHECK (unit_price >= 0)
) ENGINE=InnoDB;

-- =============================================================================
-- Starting data
-- =============================================================================

-- Starting menu (matches pos/migrations/0002_seed_data.py and pos/tests/fakes.py).
INSERT INTO menu_items (id, name, category, price, image, active) VALUES
    ('adobo',    'Chicken Adobo',      'Ulam',    55.00, '0319a.png', TRUE),
    ('menudo',   'Pork Menudo',        'Ulam',    50.00, 'f9381.png', TRUE),
    ('giniling', 'Pork Giniling',      'Ulam',    45.00, '821cd.png', TRUE),
    ('afritada', 'Chicken Afritada',   'Ulam',    55.00, 'dda82.png', TRUE),
    ('sinigang', 'Pork Sinigang',      'Ulam',    55.00, 'b63e3.png', TRUE),
    ('bistek',   'Bistek Tagalog',     'Ulam',    60.00, '95ec0.png', TRUE),
    ('chicken',  'Fried Chicken',      'Ulam',    55.00, 'e3369.png', TRUE),
    ('bicol',    'Pork Bicol Express', 'Ulam',    55.00, NULL,        FALSE),
    ('bbq',      'Pork BBQ',           'Ulam',    35.00, '69b2f.png', TRUE),
    ('fish',     'Fried Fish',         'Ulam',    45.00, '2fb7c.png', TRUE),
    ('pinakbet', 'Pinakbet',           'Gulay',   35.00, 'b848c.png', TRUE),
    ('sayote',   'Ginisang Sayote',    'Gulay',   30.00, '495b9.png', TRUE),
    ('monggo',   'Ginisang Monggo',    'Gulay',   30.00, 'aafa3.png', TRUE),
    ('chopsuey', 'Chopsuey',           'Gulay',   35.00, '63476.png', TRUE),
    ('ampalaya', 'Ginisang Ampalaya',  'Gulay',   30.00, '79555.png', TRUE),
    ('laing',    'Laing',              'Gulay',   35.00, 'ea7b2.png', TRUE),
    ('steamed',  'Steamed Rice',       'Rice',    15.00, 'fee3e.png', TRUE),
    ('fried',    'Fried Rice',         'Rice',    20.00, '038fc.png', TRUE),
    ('chips',    'Assorted Chips',     'Add-ons', 10.00, '28115.png', TRUE);

-- Demo accounts (both sign in with the password "BayleafDemo1!" — see
-- pos/security.py's `__main__` block for how these two hashes were produced;
-- they are salted PBKDF2-HMAC-SHA256, not the plaintext password).
INSERT INTO users (username, password_hash, name, role) VALUES
    ('mia.santos', 'pbkdf2_sha256$390000$a3f6e1c2b4d5f60718293a4b5c6d7e8f$01a1e244aec484d7c5df4f8b1a7b681470470843babafb0359c4f06303d9ae52', 'Mia Santos', 'cashier'),
    ('ana.reyes',  'pbkdf2_sha256$390000$7e8f9a0b1c2d3e4f5061728394a5b6c7$3cf8ec1a8c253ca828c973d03112236fcd46591fca979b6209c47bad6d84b1a2', 'Ana Reyes',  'admin');

-- No starting transactions: a canteen POS with fabricated sample sales would
-- misrepresent real activity. The first row is created the first time a
-- cashier completes a cash sale.
