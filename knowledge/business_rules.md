# Business rules

These are the store's own definitions. The table names alone don't explain them.

- **Today** is 2026-11-30, the last day in the data.
- **Revenue** (also called sales or spending) is quantity x unit_price from order_items, for completed orders only. It belongs to the day the order was placed (ordered_at), not the day it was paid or delivered.
- **Money received** is a different thing: the amounts in payments with status 'success'.
- **Units sold** means quantity, for completed orders only.
- **Price:** products.price is today's price. Past sales must use order_items.unit_price.
- **Net revenue** is revenue minus the value of returned units (returned quantity x unit_price).
- **Order value** is the revenue of one completed order.
- **Bought** means a completed order. **Placed an order** means an order with any status.
- **Repeat customer:** two or more completed orders.
- **Active customer:** at least one completed order in the last 90 days (2026-09-02 to 2026-11-30).
- **Delivery time** is the number of days from the order date to delivered_on, for delivered orders only.
- **Return rate** is returned units divided by units sold, as a percentage.
- **Shared names:** different customers can have the same name. Never add them together. Ask which one is meant, or show each one with their customer_id.
