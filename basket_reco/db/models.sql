CREATE TABLE IF NOT EXISTS restaurants (
    restaurant_id TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    cuisine       TEXT NOT NULL,
    price_tier    INTEGER NOT NULL CHECK (price_tier BETWEEN 1 AND 3),
    min_order     INTEGER NOT NULL DEFAULT 0,
    delivery_fee  INTEGER NOT NULL DEFAULT 0,
    avg_delivery_mins INTEGER NOT NULL DEFAULT 30,
    open_now      INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS dishes (
    dish_id        TEXT PRIMARY KEY,
    restaurant_id  TEXT NOT NULL REFERENCES restaurants(restaurant_id),
    name           TEXT NOT NULL,
    category       TEXT NOT NULL CHECK (category IN ('main','side','drink','dessert')),
    price          INTEGER NOT NULL,
    vegetarian     INTEGER NOT NULL DEFAULT 0,
    vegan          INTEGER NOT NULL DEFAULT 0,
    gluten_free    INTEGER NOT NULL DEFAULT 0,
    allergens      TEXT NOT NULL DEFAULT '[]',   -- JSON array
    spicy_level    INTEGER NOT NULL DEFAULT 0 CHECK (spicy_level BETWEEN 0 AND 3),
    calories       INTEGER NOT NULL DEFAULT 0,
    popularity     INTEGER NOT NULL DEFAULT 50 CHECK (popularity BETWEEN 0 AND 100),
    tags           TEXT NOT NULL DEFAULT '[]'    -- JSON array
);
