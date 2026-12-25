Allow several shops in one process

The state of the shop is spread over globals in the modules of `shop/`, so a process can hold only one. Add a
class `Shop` that holds all of it:

- `shop.Shop(**settings)` makes an empty shop. Its attributes `settings`, `events`, `catalog`, `pricing`,
  `discounts`, `stock`, `customers`, `orders`, `reports`, `audit` and `snapshot` offer the public functions of the
  module with that name, with the same arguments: `mine.orders.place("ann", {"nut": 2})`.
- Shops share nothing. What happens in one cannot be noticed in another, not even if a listener of one shop uses
  the other.
- A shop that nobody uses any more can be freed. Nothing in `shop/` keeps it alive.
- The functions of the modules keep working, also for code that imported them by name. They use `shop.default`,
  which is a `Shop`. `shop.reset()` still brings back the initial state.
- Apart from that, nothing changes, including the order of events and the text of errors.
