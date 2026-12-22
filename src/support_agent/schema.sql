CREATE TABLE customers (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL
);

CREATE TABLE products (
    sku       TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    category  TEXT NOT NULL CHECK (category IN (
        'laptop', 'phone', 'headphones', 'smartwatch', 'earbuds', 'charger', 'gift_card'
    )),
    price_egp INTEGER NOT NULL CHECK (price_egp > 0)
);

CREATE TABLE orders (
    id           INTEGER PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers (id),
    status       TEXT NOT NULL CHECK (status IN (
        'processing', 'shipped', 'delivered', 'cancelled'
    )),
    ordered_on   TEXT NOT NULL,
    delivered_on TEXT,
    -- تاريخ الاستلام موجود لو الأوردر وصل ومش موجود في أي حالة تانية
    CHECK ((status = 'delivered') = (delivered_on IS NOT NULL))
);

CREATE TABLE order_items (
    order_id       INTEGER NOT NULL REFERENCES orders (id),
    sku            TEXT NOT NULL REFERENCES products (sku),
    quantity       INTEGER NOT NULL CHECK (quantity > 0),
    -- السعر وقت الشراء لأن سعر المنتج ممكن يتغير بعد كده
    unit_price_egp INTEGER NOT NULL CHECK (unit_price_egp > 0),
    PRIMARY KEY (order_id, sku)
);

CREATE TABLE staff (
    id     TEXT PRIMARY KEY,
    name   TEXT NOT NULL,
    active INTEGER NOT NULL CHECK (active IN (0, 1))
);

CREATE TABLE return_requests (
    id                 INTEGER PRIMARY KEY,
    order_id           INTEGER NOT NULL,
    sku                TEXT NOT NULL,
    reason             TEXT NOT NULL,
    resolution         TEXT NOT NULL CHECK (resolution IN ('refund', 'replacement', 'repair')),
    refund_amount_egp  INTEGER NOT NULL CHECK (refund_amount_egp >= 0),
    customer_statement TEXT NOT NULL,
    requested_on       TEXT NOT NULL,
    approved_by        TEXT NOT NULL REFERENCES staff (id),
    approved_on        TEXT NOT NULL,
    FOREIGN KEY (order_id, sku) REFERENCES order_items (order_id, sku),
    -- الداتابيز نفسها بترفض طلبين لنفس المنتج في نفس الأوردر
    UNIQUE (order_id, sku)
);
