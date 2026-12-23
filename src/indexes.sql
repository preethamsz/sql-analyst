-- An index lets the database jump straight to the matching rows, like the index of a book.
-- Without one, it reads the whole payments table again for every order, and even a correct query can be too slow.
-- Every column that links two tables needs one. (Primary keys already have theirs.)
-- They are in their own file because the AI doesn't need to know about them.

CREATE INDEX customers_referred_by ON customers(referred_by);
CREATE INDEX orders_customer       ON orders(customer_id);
CREATE INDEX order_items_product   ON order_items(product_id);
CREATE INDEX payments_order        ON payments(order_id);
CREATE INDEX returns_item          ON returns(order_id, product_id);
CREATE INDEX reviews_product       ON reviews(product_id);
CREATE INDEX reviews_customer      ON reviews(customer_id);
