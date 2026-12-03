USE boba_shop;

-- add sample drinks to the menu
INSERT INTO menu_items (name, description, price)
VALUES
    ('Classic Milk Tea', 'Black tea with milk', 5.00),
    ('Brown Sugar Milk Tea', 'Milk tea with brown sugar syrup', 5.75),
    ('Matcha Milk Tea', 'Matcha with milk', 6.00),
    ('Thai Milk Tea', 'Thai tea with milk', 5.50),
    ('Taro Milk Tea', 'Creamy taro milk tea', 5.75),
    ('Jasmine Milk Tea', 'Jasmine green tea with milk', 5.25),
    ('Mango Green Tea', 'Green tea with mango', 5.50),
    ('Passion Fruit Green Tea', 'Green tea with passion fruit', 5.50)
ON DUPLICATE KEY UPDATE name = menu_items.name;

-- add drink sizes
INSERT INTO customizations (name, type, extra_price)
VALUES
    ('Regular', 'size', 0.00),
    ('Large', 'size', 0.75)
ON DUPLICATE KEY UPDATE name = customizations.name;

-- add sweetness levels
INSERT INTO customizations (name, type, extra_price)
VALUES
    ('0%', 'sweetness', 0.00),
    ('25%', 'sweetness', 0.00),
    ('50%', 'sweetness', 0.00),
    ('75%', 'sweetness', 0.00),
    ('100%', 'sweetness', 0.00)
ON DUPLICATE KEY UPDATE name = customizations.name;

-- add ice levels
INSERT INTO customizations (name, type, extra_price)
VALUES
    ('No Ice', 'ice', 0.00),
    ('Less Ice', 'ice', 0.00),
    ('Regular Ice', 'ice', 0.00),
    ('Extra Ice', 'ice', 0.00)
ON DUPLICATE KEY UPDATE name = customizations.name;

-- add toppings
INSERT INTO customizations (name, type, extra_price)
VALUES
    ('Boba', 'topping', 0.75),
    ('Grass Jelly', 'topping', 0.75),
    ('Pudding', 'topping', 0.75),
    ('Lychee Jelly', 'topping', 0.75),
    ('Popping Boba', 'topping', 1.00),
    ('Cheese Foam', 'topping', 1.25)
ON DUPLICATE KEY UPDATE name = customizations.name;