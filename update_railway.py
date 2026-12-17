import os
import mysql.connector

# MySQL error numbers that only mean "this was already done", so we can skip them:
# 1050 table exists, 1060 duplicate column, 1061 duplicate key name, 1062 duplicate entry
ALREADY_DONE = {1050, 1060, 1061, 1062}

conn = mysql.connector.connect(
    host=os.environ["RHOST"],
    port=int(os.environ["RPORT"]),
    user="root",
    password=os.environ["RPASS"],
    database="railway",
)
cursor = conn.cursor()


def run(title, sql):
    print("-", title)
    try:
        cursor.execute(sql)
    except mysql.connector.Error as e:
        if e.errno in ALREADY_DONE:
            print("    (already done, skipped)")
        else:
            raise


# 1) Knives: a column that says whether an item has a condition
run("cs2_items.has_condition column",
    "ALTER TABLE cs2_items ADD COLUMN has_condition TINYINT(1) NOT NULL DEFAULT 1")
run("'Default' condition",
    "INSERT IGNORE INTO item_conditions (condition_name, price_multiplier) VALUES ('Default', 1.00)")
run("5 knives",
    """INSERT IGNORE INTO cs2_items (skin_name, weapon_type, category, base_price, has_condition) VALUES
       ('Butterfly Knife', 'Knife', 'Knife', 800.00, 0),
       ('Karambit',        'Knife', 'Knife', 800.00, 0),
       ('M9 Bayonet',      'Knife', 'Knife', 800.00, 0),
       ('Talon Knife',     'Knife', 'Knife', 600.00, 0),
       ('Flip Knife',      'Knife', 'Knife', 450.00, 0)""")
run("inventory status values",
    "ALTER TABLE inventory_items MODIFY status ENUM('available','listed','in_trade') NOT NULL DEFAULT 'available'")

# 2) New tables (order matters because of the foreign keys)
run("item_listings", """CREATE TABLE IF NOT EXISTS item_listings (
  listing_id INT AUTO_INCREMENT PRIMARY KEY,
  inventory_item_id INT NOT NULL,
  seller_id INT NOT NULL,
  price DECIMAL(10,2) NOT NULL,
  listing_status ENUM('active','sold','cancelled') NOT NULL DEFAULT 'active',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (inventory_item_id) REFERENCES inventory_items(inventory_item_id),
  FOREIGN KEY (seller_id) REFERENCES users(user_id)
)""")
run("purchase_transactions", """CREATE TABLE IF NOT EXISTS purchase_transactions (
  transaction_id INT AUTO_INCREMENT PRIMARY KEY,
  buyer_id INT NOT NULL,
  seller_id INT NOT NULL,
  listing_id INT NOT NULL,
  inventory_item_id INT NOT NULL,
  price DECIMAL(10,2) NOT NULL,
  transaction_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  status ENUM('completed') NOT NULL DEFAULT 'completed',
  FOREIGN KEY (buyer_id) REFERENCES users(user_id),
  FOREIGN KEY (seller_id) REFERENCES users(user_id),
  FOREIGN KEY (listing_id) REFERENCES item_listings(listing_id),
  FOREIGN KEY (inventory_item_id) REFERENCES inventory_items(inventory_item_id)
)""")
run("seller_reviews", """CREATE TABLE IF NOT EXISTS seller_reviews (
  review_id INT AUTO_INCREMENT PRIMARY KEY,
  transaction_id INT NOT NULL UNIQUE,
  reviewer_id INT NOT NULL,
  seller_id INT NOT NULL,
  rating TINYINT NULL,
  comment VARCHAR(500) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CHECK (rating IS NULL OR rating BETWEEN 1 AND 5),
  FOREIGN KEY (transaction_id) REFERENCES purchase_transactions(transaction_id),
  FOREIGN KEY (reviewer_id) REFERENCES users(user_id),
  FOREIGN KEY (seller_id) REFERENCES users(user_id)
)""")
run("trade_offers", """CREATE TABLE IF NOT EXISTS trade_offers (
  trade_offer_id INT AUTO_INCREMENT PRIMARY KEY,
  sender_id INT NOT NULL,
  receiver_id INT NOT NULL,
  offered_item_id INT NOT NULL,
  requested_item_id INT NOT NULL,
  status ENUM('pending','accepted','rejected','cancelled') NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  responded_at TIMESTAMP NULL DEFAULT NULL,
  FOREIGN KEY (sender_id) REFERENCES users(user_id),
  FOREIGN KEY (receiver_id) REFERENCES users(user_id),
  FOREIGN KEY (offered_item_id) REFERENCES inventory_items(inventory_item_id),
  FOREIGN KEY (requested_item_id) REFERENCES inventory_items(inventory_item_id)
)""")
run("completed_trades", """CREATE TABLE IF NOT EXISTS completed_trades (
  trade_id INT AUTO_INCREMENT PRIMARY KEY,
  trade_offer_id INT NOT NULL UNIQUE,
  completion_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  trade_status ENUM('completed') NOT NULL DEFAULT 'completed',
  FOREIGN KEY (trade_offer_id) REFERENCES trade_offers(trade_offer_id)
)""")
run("price_history", """CREATE TABLE IF NOT EXISTS price_history (
  price_record_id INT AUTO_INCREMENT PRIMARY KEY,
  item_id INT NOT NULL,
  transaction_id INT NOT NULL UNIQUE,
  recorded_price DECIMAL(10,2) NOT NULL,
  recorded_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (item_id) REFERENCES cs2_items(item_id),
  FOREIGN KEY (transaction_id) REFERENCES purchase_transactions(transaction_id)
)""")
conn.commit()

# 3) The default market seller and its listed items (safe to run more than once)
run("market user",
    """INSERT IGNORE INTO users (username, email, password_hash)
       VALUES ('LoadoutX Market', 'market@loadoutx.local', '!disabled')""")
run("market wallet",
    """INSERT IGNORE INTO virtual_wallets (user_id, credit_balance)
       SELECT user_id, 0 FROM users WHERE username = 'LoadoutX Market'""")

cursor.execute(
    """SELECT COUNT(*) FROM inventory_items ii
       JOIN users u ON u.user_id = ii.user_id WHERE u.username = 'LoadoutX Market'"""
)
(market_items,) = cursor.fetchone()
if market_items == 0:
    run("market items (2 per weapon type)",
        """INSERT INTO inventory_items (user_id, item_id, item_condition, estimated_price, status)
           SELECT m.user_id, r.item_id, r.cond, ROUND(r.base_price * c.price_multiplier, 2), 'listed'
           FROM (
             SELECT item_id, base_price,
                    CASE WHEN has_condition = 0 THEN 'Default'
                         WHEN ROW_NUMBER() OVER (PARTITION BY weapon_type ORDER BY item_id) = 1 THEN 'Factory New'
                         ELSE 'Field-Tested' END AS cond,
                    ROW_NUMBER() OVER (PARTITION BY weapon_type ORDER BY item_id) AS rn
             FROM cs2_items
           ) r
           JOIN item_conditions c ON c.condition_name = r.cond
           CROSS JOIN (SELECT user_id FROM users WHERE username = 'LoadoutX Market') m
           WHERE r.rn <= 2""")
else:
    print("- market items already exist, skipped")

run("market listings",
    """INSERT INTO item_listings (inventory_item_id, seller_id, price)
       SELECT ii.inventory_item_id, ii.user_id, ii.estimated_price
       FROM inventory_items ii
       JOIN users u ON u.user_id = ii.user_id
       WHERE u.username = 'LoadoutX Market' AND ii.status = 'listed'
         AND NOT EXISTS (SELECT 1 FROM item_listings l
                         WHERE l.inventory_item_id = ii.inventory_item_id AND l.listing_status = 'active')""")

# 4) Copy any past purchases into the price history
run("price history backfill",
    """INSERT INTO price_history (item_id, transaction_id, recorded_price, recorded_date)
       SELECT ii.item_id, t.transaction_id, t.price, t.transaction_date
       FROM purchase_transactions t
       JOIN inventory_items ii ON ii.inventory_item_id = t.inventory_item_id
       WHERE t.transaction_id NOT IN (SELECT transaction_id FROM price_history)""")
conn.commit()

# 5) Report
cursor.execute("SHOW TABLES")
tables = sorted(t[0] for t in cursor.fetchall())
print()
print("Tables (%d): %s" % (len(tables), ", ".join(tables)))
for label, query in [
    ("cs2_items", "SELECT COUNT(*) FROM cs2_items"),
    ("active listings", "SELECT COUNT(*) FROM item_listings WHERE listing_status = 'active'"),
    ("users", "SELECT COUNT(*) FROM users"),
]:
    cursor.execute(query)
    print("%s: %s" % (label, cursor.fetchone()[0]))

cursor.close()
conn.close()