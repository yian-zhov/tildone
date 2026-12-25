Make the order book fast with a hundred thousand open orders

`exchange.Book` is correct but looks through its orders again and again, so a day with many open orders takes hours.
Make every operation of `Book` fast, however many orders are open and however they are spread: many prices with few
orders each, or few prices with very many.

- Results must stay exactly the same: trades and their order, return values, errors. `docs/matching.md` describes
  them, and the present code is right.
- "Every operation" includes `cancel`, `amend`, `depth`, `ahead` and refused `fok` orders, not only new orders.
  An operation that returns a list may take time for each entry of that list.
- `tests/test_speed.py` measures the processor time of this process, so do not move work to other processes.
