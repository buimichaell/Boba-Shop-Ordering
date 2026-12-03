-- create the database
CREATE DATABASE IF NOT EXISTS boba_shop;
USE boba_shop;

-- stores customer and admin accounts
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('customer', 'admin') DEFAULT 'customer'
);

-- stores the drinks available on the menu
CREATE TABLE IF NOT EXISTS menu_items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    description VARCHAR(255),
    price DECIMAL(6, 2) NOT NULL,
    is_available BOOLEAN DEFAULT TRUE,
    CHECK (price >= 0)
);

-- stores available drink customizations
CREATE TABLE IF NOT EXISTS customizations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    type ENUM('size', 'sweetness', 'ice', 'topping') NOT NULL,
    extra_price DECIMAL(6, 2) DEFAULT 0.00,
    is_available BOOLEAN DEFAULT TRUE,
    UNIQUE (name, type),
    CHECK (extra_price >= 0)
);

-- stores customer orders and their current status
CREATE TABLE IF NOT EXISTS orders (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    status ENUM(
        'pending',
        'preparing',
        'ready',
        'completed',
        'cancelled'
    ) DEFAULT 'pending',
    total_price DECIMAL(10, 2) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id),
    CHECK (total_price >= 0)
);

-- stores the individual drinks in each order
CREATE TABLE IF NOT EXISTS order_items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    menu_item_id INT NOT NULL,
    quantity INT NOT NULL DEFAULT 1,
    unit_price DECIMAL(6, 2) NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(id),
    FOREIGN KEY (menu_item_id) REFERENCES menu_items(id),
    CHECK (quantity > 0),
    CHECK (unit_price >= 0)
);

-- connects each ordered drink to its customizations
CREATE TABLE IF NOT EXISTS order_item_customizations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    order_item_id INT NOT NULL,
    customization_id INT NOT NULL,
    price_at_order DECIMAL(6, 2) NOT NULL,
    FOREIGN KEY (order_item_id) REFERENCES order_items(id),
    FOREIGN KEY (customization_id) REFERENCES customizations(id),
    UNIQUE (order_item_id, customization_id),
    CHECK (price_at_order >= 0)
);