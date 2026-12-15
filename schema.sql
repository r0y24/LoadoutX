CREATE DATABASE IF NOT EXISTS loadoutx;
USE loadoutx;

CREATE TABLE IF NOT EXISTS users (
  user_id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(50) NOT NULL UNIQUE,
  email VARCHAR(100) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  profile_details TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS virtual_wallets (
  wallet_id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL UNIQUE,
  credit_balance DECIMAL(10,2) NOT NULL DEFAULT 1000.00,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS password_resets (
  reset_id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  token_hash CHAR(64) NOT NULL UNIQUE,
  expires_at DATETIME NOT NULL,
  used TINYINT(1) NOT NULL DEFAULT 0,
  FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS item_conditions (
  condition_name VARCHAR(30) PRIMARY KEY,
  price_multiplier DECIMAL(4,2) NOT NULL
);

INSERT IGNORE INTO item_conditions (condition_name, price_multiplier) VALUES
('Factory New', 1.00),
('Minimal Wear', 0.85),
('Field-Tested', 0.70),
('Well-Worn', 0.55),
('Battle-Scarred', 0.45);

CREATE TABLE IF NOT EXISTS cs2_items (
  item_id INT AUTO_INCREMENT PRIMARY KEY,
  skin_name VARCHAR(100) NOT NULL,
  weapon_type VARCHAR(50) NOT NULL,
  category VARCHAR(50) NOT NULL,
  base_price DECIMAL(10,2) NOT NULL DEFAULT 40.00,
  UNIQUE (skin_name, weapon_type)
);

INSERT IGNORE INTO cs2_items (skin_name, weapon_type, category, base_price) VALUES
('Wild Lotus','AK-47','Rifle',300.00),
('Fire Serpent','AK-47','Rifle',300.00),
('Vulcan','AK-47','Rifle',150.00),
('Fuel Injector','AK-47','Rifle',40.00),
('Bloodsport','AK-47','Rifle',150.00),
('Howl','M4A4','Rifle',300.00),
('Buzz Kill','M4A4','Rifle',40.00),
('Eye of Horus','M4A4','Rifle',150.00),
('Falak','M4A4','Rifle',40.00),
('Emperor','M4A4','Rifle',150.00),
('Hot Rod','M4A1-S','Rifle',40.00),
('Blue Phosphor','M4A1-S','Rifle',150.00),
('Printstream','M4A1-S','Rifle',150.00),
('Mecha Industries','M4A1-S','Rifle',40.00),
('Guardian','M4A1-S','Rifle',40.00),
('Dragon Lore','AWP','Sniper Rifle',300.00),
('Gungnir','AWP','Sniper Rifle',300.00),
('Wildfire','AWP','Sniper Rifle',40.00),
('Prince','AWP','Sniper Rifle',150.00),
('Desert Hydra','AWP','Sniper Rifle',150.00),
('Target Acquired','USP-S','Pistol',40.00),
('Orion','USP-S','Pistol',40.00),
('Kill Confirmed','USP-S','Pistol',40.00),
('Traitor','USP-S','Pistol',40.00),
('Road Rash','USP-S','Pistol',40.00),
('Gamma Doppler','Glock-18','Pistol',150.00),
('Fade','Glock-18','Pistol',150.00),
('Dragon Tattoo','Glock-18','Pistol',40.00),
('Nuclear Garden','Glock-18','Pistol',40.00),
('Vogue','Glock-18','Pistol',40.00),
('Blaze','Desert Eagle','Pistol',40.00),
('Sunset Storm','Desert Eagle','Pistol',40.00),
('Ocean Drive','Desert Eagle','Pistol',40.00),
('Crimson Web','Desert Eagle','Pistol',40.00),
('Fennec Fox','Desert Eagle','Pistol',40.00),
('Kami','Five-SeveN','Pistol',40.00),
('Fall Hazard','Five-SeveN','Pistol',40.00),
('Neon Kimono','Five-SeveN','Pistol',40.00),
('Berries and Cherries','Five-SeveN','Pistol',40.00),
('Angry Mob','Five-SeveN','Pistol',40.00),
('Fuel Injector','Tec-9','Pistol',40.00),
('Bamboo Forest','Tec-9','Pistol',40.00),
('Whiteout','Tec-9','Pistol',40.00),
('Isaac','Tec-9','Pistol',40.00),
('Brother','Tec-9','Pistol',40.00),
('Wild Lily','MP9','SMG',40.00),
('Hot Rod','MP9','SMG',40.00),
('Bulldozer','MP9','SMG',40.00),
('Mount Fuzi','MP9','SMG',40.00),
('Latte Rush','MP9','SMG',40.00),
('Fade','MAC-10','SMG',40.00),
('Neon Rider','MAC-10','SMG',40.00),
('Disco Tech','MAC-10','SMG',40.00),
('Candy Apple','MAC-10','SMG',40.00),
('Cat Fight','MAC-10','SMG',40.00);

CREATE TABLE IF NOT EXISTS inventory_items (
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