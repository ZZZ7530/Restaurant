-- Railway demo seed. This file only inserts missing presentation data.
-- It intentionally contains no administrators, customers, reservations, orders, or LINE bindings.

INSERT INTO restaurant_tables (table_number, display_name, floor, is_active)
SELECT '1', '1F-1', '一樓', 1
WHERE NOT EXISTS (SELECT 1 FROM restaurant_tables WHERE table_number = '1');

INSERT INTO restaurant_tables (table_number, display_name, floor, is_active)
SELECT '2', '1F-2', '一樓', 1
WHERE NOT EXISTS (SELECT 1 FROM restaurant_tables WHERE table_number = '2');

INSERT INTO restaurant_tables (table_number, display_name, floor, is_active)
SELECT '3', '1F-3', '一樓', 1
WHERE NOT EXISTS (SELECT 1 FROM restaurant_tables WHERE table_number = '3');

INSERT INTO restaurant_tables (table_number, display_name, floor, is_active)
SELECT '5', '1F-5', '一樓', 1
WHERE NOT EXISTS (SELECT 1 FROM restaurant_tables WHERE table_number = '5');

INSERT INTO restaurant_tables (table_number, display_name, floor, is_active)
SELECT '6', '1F-6', '一樓', 1
WHERE NOT EXISTS (SELECT 1 FROM restaurant_tables WHERE table_number = '6');

INSERT INTO restaurant_tables (table_number, display_name, floor, is_active)
SELECT '21', '2F-21', '二樓', 1
WHERE NOT EXISTS (SELECT 1 FROM restaurant_tables WHERE table_number = '21');

INSERT INTO restaurant_tables (table_number, display_name, floor, is_active)
SELECT '22', '2F-22', '二樓', 1
WHERE NOT EXISTS (SELECT 1 FROM restaurant_tables WHERE table_number = '22');

INSERT INTO restaurant_tables (table_number, display_name, floor, is_active)
SELECT '23', '2F-23', '二樓', 1
WHERE NOT EXISTS (SELECT 1 FROM restaurant_tables WHERE table_number = '23');

INSERT INTO menu_categories (name, description, sort_order, is_active)
SELECT '招牌海鮮', '適合聚餐共享的招牌海鮮料理。', 1, 1
WHERE NOT EXISTS (SELECT 1 FROM menu_categories WHERE name = '招牌海鮮');

INSERT INTO menu_categories (name, description, sort_order, is_active)
SELECT '熱炒料理', '現點現炒，鑊氣香足。', 2, 1
WHERE NOT EXISTS (SELECT 1 FROM menu_categories WHERE name = '熱炒料理');

INSERT INTO menu_categories (name, description, sort_order, is_active)
SELECT '湯品主食', '湯品、米粉湯、飯麵類。', 3, 1
WHERE NOT EXISTS (SELECT 1 FROM menu_categories WHERE name = '湯品主食');

INSERT INTO menu_categories (name, description, sort_order, is_active)
SELECT '炸物點心', '酥炸點心與人氣小菜。', 4, 1
WHERE NOT EXISTS (SELECT 1 FROM menu_categories WHERE name = '炸物點心');

INSERT INTO menu_categories (name, description, sort_order, is_active)
SELECT '燒烤時價', '依每日漁獲與市場價格供應。', 5, 1
WHERE NOT EXISTS (SELECT 1 FROM menu_categories WHERE name = '燒烤時價');

SET @cat_seafood = (SELECT id FROM menu_categories WHERE name = '招牌海鮮' LIMIT 1);
SET @cat_stir_fry = (SELECT id FROM menu_categories WHERE name = '熱炒料理' LIMIT 1);
SET @cat_soup = (SELECT id FROM menu_categories WHERE name = '湯品主食' LIMIT 1);
SET @cat_fried = (SELECT id FROM menu_categories WHERE name = '炸物點心' LIMIT 1);
SET @cat_grill = (SELECT id FROM menu_categories WHERE name = '燒烤時價' LIMIT 1);

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_seafood, '紅燒魚', '魚肉鮮嫩入味，適合多人分享。', 700.00, 'images/background/紅燒魚.jpeg', 1, 1, 1
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '紅燒魚');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_seafood, '三杯小卷', '小卷鮮甜，三杯香氣濃郁。', 480.00, 'images/background/菜單-三杯小卷.png', 1, 1, 2
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '三杯小卷');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_seafood, '川燙白蝦', '新鮮白蝦，保留原味鮮甜。', 280.00, 'images/background/菜單-川燙白蝦.png', 1, 1, 3
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '川燙白蝦');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_stir_fry, '炒海瓜子', '海瓜子鮮香下飯。', 250.00, 'images/background/菜單-炒海瓜子.jpg', 1, 0, 10
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '炒海瓜子');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_stir_fry, '酸菜魚肉', '酸香開胃的魚肉料理。', 450.00, 'images/background/菜單-酸菜魚肉.jpg', 1, 0, 11
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '酸菜魚肉');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_soup, '魚翅羹', '濃郁海鮮羹湯，適合聚餐共享。', 900.00, 'images/background/魚翅羹.jpg', 1, 1, 20
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '魚翅羹');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_soup, '魚肉米粉湯', '鮮甜魚湯搭配米粉。', 480.00, 'images/background/菜單-魚肉米粉湯.jpg', 1, 0, 21
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '魚肉米粉湯');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_soup, '蛤蜊湯', '蛤蜊湯頭清甜。', 200.00, 'images/background/菜單-蛤蜊湯.png', 1, 0, 22
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '蛤蜊湯');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_soup, '炒飯', '粒粒分明的家常炒飯。', 80.00, 'images/background/菜單-炒飯.png', 1, 0, 23
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '炒飯');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_fried, '月亮蝦餅', '外酥內彈的人氣蝦餅。', 250.00, 'images/background/菜單-月亮蝦餅.jpg', 1, 0, 30
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '月亮蝦餅');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_fried, '鳳梨蝦球', '蝦球鮮彈，搭配鳳梨清甜。', 300.00, 'images/background/菜單-鳳梨蝦球.jpg', 1, 0, 31
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '鳳梨蝦球');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_grill, '烤蚵仔', '炭烤香氣十足的鮮蚵。', 200.00, 'images/background/菜單-烤蚵仔.jpg', 1, 0, 40
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '烤蚵仔');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_grill, '烤明蝦', '依每日進貨調整價格。', 0.00, 'images/background/菜單-烤明蝦.jpg', 1, 0, 41
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '烤明蝦');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_grill, '烤鮮魚', '依當日魚獲供應。', 0.00, 'images/background/菜單-烤鮮魚.jpg', 1, 0, 42
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '烤鮮魚');

INSERT INTO menu_items (category_id, name, description, price, image_url, is_available, is_featured, sort_order)
SELECT @cat_grill, '蒜蓉龍蝦', '時令龍蝦料理，請洽店家。', 0.00, 'images/background/菜單-蒜蓉龍蝦.jpg', 1, 0, 43
WHERE NOT EXISTS (SELECT 1 FROM menu_items WHERE name = '蒜蓉龍蝦');

INSERT INTO restaurant_settings (setting_key, setting_value)
SELECT 'restaurant_name', '上漁港活海產'
WHERE NOT EXISTS (SELECT 1 FROM restaurant_settings WHERE setting_key = 'restaurant_name');

INSERT INTO restaurant_settings (setting_key, setting_value)
SELECT 'phone', '07 698 9266'
WHERE NOT EXISTS (SELECT 1 FROM restaurant_settings WHERE setting_key = 'phone');

INSERT INTO restaurant_settings (setting_key, setting_value)
SELECT 'address', '852 高雄市茄萣區崎漏里大發路 99 號'
WHERE NOT EXISTS (SELECT 1 FROM restaurant_settings WHERE setting_key = 'address');

INSERT INTO restaurant_settings (setting_key, setting_value)
SELECT 'business_hours', '週二休；週一、三至六 10:00-21:00；週日 09:30-21:00'
WHERE NOT EXISTS (SELECT 1 FROM restaurant_settings WHERE setting_key = 'business_hours');
