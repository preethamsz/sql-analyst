# Business rules

These are the store's own definitions. Table names alone don't explain them.

- **Today** is 2026-11-30, the last day in the data.
- **Revenue** (or sales) is quantity x unit_price, for completed orders only.
- **Units sold** means quantity, for completed orders only.
- **Price:** products.price is today's price. Past sales must use order_items.unit_price.
- **Net revenue** is revenue minus the value of returned units (returned quantity x unit_price).
- **Average order value** is revenue divided by the number of completed orders.
- **Bought** means a completed order. **Placed an order** means an order with any status.
- **Repeat customer:** two or more completed orders.
- **Active customer:** at least one completed order in the last 90 days (2026-09-02 to 2026-11-30).
- **Delivery time** is the number of days from the order date to delivered_on, for delivered orders only.
- **Return rate** is returned units divided by units sold, as a percentage.
- **Money received** means payments with status 'success'.
