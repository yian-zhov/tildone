# Matching

A `Book` holds the open orders for one product. Prices are whole numbers from 1 to 1,000,000; quantities are whole
numbers of at least 1.

## Priority

A new order trades with open orders of the other side, as long as their price is at least as good as its own:

1. the best price first: the lowest sell price for a buyer, the highest buy price for a seller;
2. at the same price, the order that has been waiting longest.

Each trade happens at the price of the waiting order. An order that is filled leaves the book.

## Kinds of orders

| Kind | What happens to the part that cannot trade at once |
|---|---|
| `limit` | it stays in the book |
| `ioc` ("immediate or cancel") | it is dropped |
| `fok` ("fill or kill") | the order trades completely or not at all; it never stays |

## Operations

- `submit(id, side, price, quantity, kind="limit")` returns the trades as `Trade(maker, taker, price, quantity)`.
  An id that is in the book cannot be used. Once its order has left the book, it can be used again, for a new
  order that has nothing to do with the old one.
- `cancel(id)` removes an order and returns the quantity that was still open.
- `amend(id, price, quantity)` changes an open order, and returns trades like `submit`. `quantity` is the new open
  quantity. With the same price and a quantity that is not larger, the order keeps its place in the queue.
  Otherwise it loses its place, and is treated like a new `limit` order with the same id and side.
- `open_quantity(id)` is the quantity that is still open.
- `ahead(id)` is the total quantity of the orders at the same price that will trade before this one.
- `best(side)` is the best price of a side and the total quantity at that price, or `None` if the side is empty.
- `depth(side, price)` is the total quantity of the orders on a side whose price is `price` or better.
- `levels(side, count)` lists the best `count` prices of a side with their total quantity, best first.
- `orders(side)` lists `(id, price, quantity)` in the order in which they will trade.

An operation on an id that is not in the book raises `UnknownOrder`. Wrong arguments raise `ValueError`. In both
cases the book does not change.
