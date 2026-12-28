# micro-profit-lab

One question: would small trades, risking $1 to win $1, have made money after real costs?

Three strategies are tested on past 1-minute prices of EUR/USD, gold and Ethereum. This project
only looks at the past. It holds no trading code, no broker link, no account and no key, and it
can't place an order, pretend or real, with anyone.

- **[PLAN.md](PLAN.md):** the rules, costs and pass marks, written down before any result was seen.
- **results/prices.json:** checks on the prices themselves.
- **results/older.json:** every setting tried on 2020 to 2023.
- **results/RESULTS.md and unseen.json:** the one test on 2024 to 2026, once it has run.

## Second test: the 15 coins

A separate question, in its own folder: does holding the strongest of 15 big coins for weeks beat
holding Bitcoin? The answer was no: see [the results](coins15/results/RESULTS.md) and [its plan](coins15/PLAN.md). It has its own rules, prices and results, and changes
nothing in the first test. It runs under Actions as "3. The 15-coin test".

## Running it

It runs on GitHub, under Actions, and needs Python 3.13 with numpy.

    python -m lab.run prices
    python -m lab.run older
    python -m lab.run unseen     # works once
    python -m pytest -q          # made-up prices only

## Prices

EUR/USD and gold come from [HistData.com](https://www.histdata.com/), Ethereum from
[Binance Vision](https://data.binance.vision/) (personal, non-commercial research). No price file
is kept in this project, only the results worked out from them.

Nothing here is investment advice, and a past result is no promise.
