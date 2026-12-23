-- Dates are stored as text: YYYY-MM-DD, or YYYY-MM-DD HH:MM:SS where the time matters.

CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    city        TEXT NOT NULL,
    signup_date TEXT NOT NULL,
    referred_by INTEGER REFERENCES customers(customer_id)   -- empty if nobody referred them
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    category   TEXT NOT NULL,
    price      REAL NOT NULL CHECK (price > 0)              -- price per unit today
);

CREATE TABLE orders (
    order_id    INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    ordered_at  TEXT NOT NULL,
    channel     TEXT NOT NULL CHECK (channel IN ('app', 'website', 'store')),
    status      TEXT NOT NULL CHECK (status IN ('completed', 'cancelled', 'pending'))
);

CREATE TABLE order_items (
    order_id   INTEGER NOT NULL REFERENCES orders(order_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity   INTEGER NOT NULL CHECK (quantity > 0),
    unit_price REAL NOT NULL CHECK (unit_price > 0),        -- price per unit when it was ordered
    PRIMARY KEY (order_id, product_id)
);

CREATE TABLE payments (                                     -- one row for every attempt to pay
    payment_id INTEGER PRIMARY KEY,
    order_id   INTEGER NOT NULL REFERENCES orders(order_id),
    paid_at    TEXT NOT NULL,
    method     TEXT NOT NULL,
    amount     REAL NOT NULL CHECK (amount > 0),
    status     TEXT NOT NULL CHECK (status IN ('success', 'failed', 'refunded'))
);

CREATE TABLE shipments (                                    -- app and website orders only
    order_id     INTEGER PRIMARY KEY REFERENCES orders(order_id),
    shipped_on   TEXT NOT NULL,
    delivered_on TEXT                                       -- empty until it arrives
);

CREATE TABLE returns (
    return_id   INTEGER PRIMARY KEY,
    order_id    INTEGER NOT NULL,
    product_id  INTEGER NOT NULL,
    quantity    INTEGER NOT NULL CHECK (quantity > 0),
    returned_on TEXT NOT NULL,
    reason      TEXT NOT NULL,
    FOREIGN KEY (order_id, product_id) REFERENCES order_items(order_id, product_id)
);

CREATE TABLE reviews (
    review_id   INTEGER PRIMARY KEY,
    product_id  INTEGER NOT NULL REFERENCES products(product_id),
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    rating      INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment     TEXT,                                       -- empty if they only gave stars
    reviewed_on TEXT NOT NULL
);
