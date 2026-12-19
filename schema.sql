-- LoadoutX database (CSE370). Run this once on an empty MySQL server (XAMPP).
CREATE DATABASE IF NOT EXISTS loadoutx;
USE loadoutx;

-- Accounts and wallets -------------------------------------------------------
CREATE TABLE users (
  user_id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(50) NOT NULL UNIQUE,
  email VARCHAR(100) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  profile_details TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE virtual_wallets (
  wallet_id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL UNIQUE,
  credit_balance DECIMAL(10,2) NOT NULL DEFAULT 1000.00,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE password_resets (
  reset_id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  token_hash CHAR(64) NOT NULL UNIQUE,
  expires_at DATETIME NOT NULL,
  used TINYINT(1) NOT NULL DEFAULT 0,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

-- Item catalog ---------------------------------------------------------------
CREATE TABLE item_conditions (
  condition_name VARCHAR(30) PRIMARY KEY,
  price_multiplier DECIMAL(4,2) NOT NULL
);

INSERT INTO item_conditions (condition_name, price_multiplier) VALUES
('Factory New', 1.00),
('Minimal Wear', 0.85),
('Field-Tested', 0.70),
('Well-Worn', 0.55),
('Battle-Scarred', 0.45),
('Default', 1.00);

CREATE TABLE cs2_items (
  item_id INT AUTO_INCREMENT PRIMARY KEY,
  skin_name VARCHAR(100) NOT NULL,
  weapon_type VARCHAR(50) NOT NULL,
  category VARCHAR(50) NOT NULL,
  base_price DECIMAL(10,2) NOT NULL DEFAULT 40.00,
  has_condition TINYINT(1) NOT NULL DEFAULT 1,
  UNIQUE (skin_name, weapon_type)
);

INSERT INTO cs2_items (skin_name, weapon_type, category, base_price, has_condition) VALUES
('Wild Lotus','AK-47','Rifle',300.00,1),
('Fire Serpent','AK-47','Rifle',300.00,1),
('Vulcan','AK-47','Rifle',150.00,1),
('Fuel Injector','AK-47','Rifle',40.00,1),
('Bloodsport','AK-47','Rifle',150.00,1),
('Howl','M4A4','Rifle',300.00,1),
('Buzz Kill','M4A4','Rifle',40.00,1),
('Eye of Horus','M4A4','Rifle',150.00,1),
('Falak','M4A4','Rifle',40.00,1),
('Emperor','M4A4','Rifle',150.00,1),
('Hot Rod','M4A1-S','Rifle',40.00,1),
('Blue Phosphor','M4A1-S','Rifle',150.00,1),
('Printstream','M4A1-S','Rifle',150.00,1),
('Mecha Industries','M4A1-S','Rifle',40.00,1),
('Guardian','M4A1-S','Rifle',40.00,1),
('Dragon Lore','AWP','Sniper Rifle',300.00,1),
('Gungnir','AWP','Sniper Rifle',300.00,1),
('Wildfire','AWP','Sniper Rifle',40.00,1),
('Prince','AWP','Sniper Rifle',150.00,1),
('Desert Hydra','AWP','Sniper Rifle',150.00,1),
('Target Acquired','USP-S','Pistol',40.00,1),
('Orion','USP-S','Pistol',40.00,1),
('Kill Confirmed','USP-S','Pistol',40.00,1),
('Traitor','USP-S','Pistol',40.00,1),
('Road Rash','USP-S','Pistol',40.00,1),
('Gamma Doppler','Glock-18','Pistol',150.00,1),
('Fade','Glock-18','Pistol',150.00,1),
('Dragon Tattoo','Glock-18','Pistol',40.00,1),
('Nuclear Garden','Glock-18','Pistol',40.00,1),
('Vogue','Glock-18','Pistol',40.00,1),
('Blaze','Desert Eagle','Pistol',40.00,1),
('Sunset Storm','Desert Eagle','Pistol',40.00,1),
('Ocean Drive','Desert Eagle','Pistol',40.00,1),
('Crimson Web','Desert Eagle','Pistol',40.00,1),
('Fennec Fox','Desert Eagle','Pistol',40.00,1),
('Kami','Five-SeveN','Pistol',40.00,1),
('Fall Hazard','Five-SeveN','Pistol',40.00,1),
('Neon Kimono','Five-SeveN','Pistol',40.00,1),
('Berries and Cherries','Five-SeveN','Pistol',40.00,1),
('Angry Mob','Five-SeveN','Pistol',40.00,1),
('Fuel Injector','Tec-9','Pistol',40.00,1),
('Bamboo Forest','Tec-9','Pistol',40.00,1),
('Whiteout','Tec-9','Pistol',40.00,1),
('Isaac','Tec-9','Pistol',40.00,1),
('Brother','Tec-9','Pistol',40.00,1),
('Wild Lily','MP9','SMG',40.00,1),
('Hot Rod','MP9','SMG',40.00,1),
('Bulldozer','MP9','SMG',40.00,1),
('Mount Fuzi','MP9','SMG',40.00,1),
('Latte Rush','MP9','SMG',40.00,1),
('Fade','MAC-10','SMG',40.00,1),
('Neon Rider','MAC-10','SMG',40.00,1),
('Disco Tech','MAC-10','SMG',40.00,1),
('Candy Apple','MAC-10','SMG',40.00,1),
('Cat Fight','MAC-10','SMG',40.00,1),
('Butterfly Knife','Knife','Knife',800.00,0),
('Karambit','Knife','Knife',800.00,0),
('M9 Bayonet','Knife','Knife',800.00,0),
('Talon Knife','Knife','Knife',600.00,0),
('Flip Knife','Knife','Knife',450.00,0);

-- Inventories, marketplace and purchases -------------------------------------
CREATE TABLE inventory_items (
  inventory_item_id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  item_id INT NOT NULL,
  item_condition VARCHAR(30) NOT NULL DEFAULT 'Field-Tested',
  estimated_price DECIMAL(10,2) NOT NULL,
  status ENUM('available','listed','in_trade') NOT NULL DEFAULT 'available',
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
  FOREIGN KEY (item_id) REFERENCES cs2_items(item_id),
  FOREIGN KEY (item_condition) REFERENCES item_conditions(condition_name)
);

CREATE TABLE item_listings (
  listing_id INT AUTO_INCREMENT PRIMARY KEY,
  inventory_item_id INT NOT NULL,
  seller_id INT NOT NULL,
  price DECIMAL(10,2) NOT NULL,
  listing_status ENUM('active','sold','cancelled') NOT NULL DEFAULT 'active',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (inventory_item_id) REFERENCES inventory_items(inventory_item_id),
  FOREIGN KEY (seller_id) REFERENCES users(user_id)
);

CREATE TABLE purchase_transactions (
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
);

CREATE TABLE price_history (
  price_record_id INT AUTO_INCREMENT PRIMARY KEY,
  item_id INT NOT NULL,
  transaction_id INT NOT NULL UNIQUE,
  recorded_price DECIMAL(10,2) NOT NULL,
  recorded_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (item_id) REFERENCES cs2_items(item_id),
  FOREIGN KEY (transaction_id) REFERENCES purchase_transactions(transaction_id)
);

CREATE TABLE seller_reviews (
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
);

-- Trades (several items on each side) ----------------------------------------
CREATE TABLE trade_offers (
  trade_offer_id INT AUTO_INCREMENT PRIMARY KEY,
  sender_id INT NOT NULL,
  receiver_id INT NOT NULL,
  status ENUM('pending','accepted','rejected','cancelled') NOT NULL DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  responded_at TIMESTAMP NULL DEFAULT NULL,
  FOREIGN KEY (sender_id) REFERENCES users(user_id),
  FOREIGN KEY (receiver_id) REFERENCES users(user_id)
);

CREATE TABLE trade_offer_items (
  trade_offer_id INT NOT NULL,
  inventory_item_id INT NOT NULL,
  side ENUM('offered','requested') NOT NULL,
  PRIMARY KEY (trade_offer_id, inventory_item_id),
  FOREIGN KEY (trade_offer_id) REFERENCES trade_offers(trade_offer_id) ON DELETE CASCADE,
  FOREIGN KEY (inventory_item_id) REFERENCES inventory_items(inventory_item_id)
);

CREATE TABLE completed_trades (
  trade_id INT AUTO_INCREMENT PRIMARY KEY,
  trade_offer_id INT NOT NULL UNIQUE,
  completion_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  trade_status ENUM('completed') NOT NULL DEFAULT 'completed',
  FOREIGN KEY (trade_offer_id) REFERENCES trade_offers(trade_offer_id)
);

-- Default marketplace: the system seller "LoadoutX Market" with 2 listed items per weapon type
INSERT INTO users (username, email, password_hash)
VALUES ('LoadoutX Market', 'market@loadoutx.local', '!disabled');

INSERT INTO virtual_wallets (user_id, credit_balance)
SELECT user_id, 0 FROM users WHERE username = 'LoadoutX Market';

INSERT INTO inventory_items (user_id, item_id, item_condition, estimated_price, status)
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
WHERE r.rn <= 2;

INSERT INTO item_listings (inventory_item_id, seller_id, price)
SELECT ii.inventory_item_id, ii.user_id, ii.estimated_price
FROM inventory_items ii
JOIN users u ON u.user_id = ii.user_id
WHERE u.username = 'LoadoutX Market';