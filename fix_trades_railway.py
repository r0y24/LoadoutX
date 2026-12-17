import os
import mysql.connector

conn = mysql.connector.connect(
    host=os.environ["RHOST"],
    port=int(os.environ["RPORT"]),
    user="root",
    password=os.environ["RPASS"],
    database="railway",
)
cursor = conn.cursor()

# Free any item that was reserved by an old one-item offer
cursor.execute("UPDATE inventory_items SET status = 'available' WHERE status = 'in_trade'")

# Remove the old trade tables (children first because of the foreign keys)
cursor.execute("DROP TABLE IF EXISTS completed_trades")
cursor.execute("DROP TABLE IF EXISTS trade_offer_items")
cursor.execute("DROP TABLE IF EXISTS trade_offers")

# Create the new multi-item versions
cursor.execute("""CREATE TABLE trade_offers (
  trade_offer_id INT AUTO_INCREMENT PRIMARY KEY,
  sender_id INT NOT NULL,
  receiver_id INT NOT NULL,
  status ENUM('pending','accepted','rejected','cancelled') NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  responded_at TIMESTAMP NULL DEFAULT NULL,
  FOREIGN KEY (sender_id) REFERENCES users(user_id),
  FOREIGN KEY (receiver_id) REFERENCES users(user_id)
)""")
cursor.execute("""CREATE TABLE trade_offer_items (
  trade_offer_id INT NOT NULL,
  inventory_item_id INT NOT NULL,
  side ENUM('offered','requested') NOT NULL,
  PRIMARY KEY (trade_offer_id, inventory_item_id),
  FOREIGN KEY (trade_offer_id) REFERENCES trade_offers(trade_offer_id) ON DELETE CASCADE,
  FOREIGN KEY (inventory_item_id) REFERENCES inventory_items(inventory_item_id)
)""")
cursor.execute("""CREATE TABLE completed_trades (
  trade_id INT AUTO_INCREMENT PRIMARY KEY,
  trade_offer_id INT NOT NULL UNIQUE,
  completion_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  trade_status ENUM('completed') NOT NULL DEFAULT 'completed',
  FOREIGN KEY (trade_offer_id) REFERENCES trade_offers(trade_offer_id)
)""")
conn.commit()

cursor.execute("SHOW TABLES")
tables = sorted(t[0] for t in cursor.fetchall())
print("Tables (%d): %s" % (len(tables), ", ".join(tables)))

cursor.close()
conn.close()