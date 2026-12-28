# The plan, written before any result

Written December 28, 2026. `plan.json` holds the same figures for the program. A fingerprint of
the plan and the code is saved with every result, and the unseen prices only open if it still matches.
Anything changed since then is listed in [CHANGES.md](CHANGES.md).

## Prices

| | Older prices | Unseen prices |
|---|---|---|
| Months | January 2020 to December 2023 | January 2024 to November 2026 |
| Used for | Trying 4 settings per strategy and market, picking one | One test of the picked setting, once |

- **EUR/USD and gold:** HistData.com, every bid and ask, made into 1-minute bars.
- **Ethereum:** Binance, 1-minute prices against USDT, a coin that tracks the dollar.
- **Bitcoin is left out:** at $1 risk, the smallest usual broker trade (0.01 BTC) needs a stop
  closer than Bitcoin's normal 15-minute move.
- **Not a broker's own prices.** A broker's quotes differ a little from minute to minute.
- **Not fully unseen by the author.** Claude wrote the rules and may know roughly how these markets
  moved after 2023. It hasn't seen how these rules do on them.

## Money

- Each trade risks $1 and aims to win $1, both after costs.
- The size is the largest one whose stop is still at least one usual 15-minute range away (ATR 14).
- Smallest sizes: 1,000 euros, 0.01 ounce of gold, 0.1 ETH. If the smallest size would risk over
  $1, there is no trade.
- No trade if costs are over 25% of the target.
- One position at a time. Out after 4 hours at the latest.
- EUR/USD and gold: new trades from 06:00 to 20:00 UTC on weekdays, everything closed at 20:55.
- No new trades after losing $10 in a day or $30 in a week.

## Costs

| | Usual spread | Slippage, each way |
|---|---|---|
| EUR/USD | 0.6 pip | 0.1 pip |
| Gold | 0.0207% of the price ($0.75 at $3,623) | 0.00137% ($0.05 at $3,640) |
| Ethereum | 0.063% of the price ($1.00 at $1,580) | 0.0095% ($0.15 at $1,580) |

- The spreads were read in December 2026: EUR/USD and Ethereum at Exness (measured by another site
  in a quiet week), gold at Capital.com. The slippage is an estimate.
- **They widen.** For EUR/USD and gold, whenever the source's own spread is wider than its middle
  daytime value of the month before, the broker's spread widens by the same factor (up to 10
  times). It never gets narrower than usual. For Ethereum it doubles right after a minute that
  moved over 3 times its usual range.
- No new trade while the spread is over 1.5 times the usual one.
- There is no news calendar. News shows up only through wider spreads and jumps in price.

## Fills

- A signal is seen at the close of a minute. The trade starts at the open of the next one.
- Buys pay the ask and sells get the bid, plus slippage.
- **If the stop and the target are both inside one minute, it is a loss.**
- If the price jumps past the stop, the loss is as big as the jump makes it.
- The target pays exactly $1, never more.

## The three strategies

1. **trend_pullback:** the 15-minute trend is clear (EMA 20 against EMA 50, ADX at least 20 or 25),
   the price dipped back to its 5-minute average (EMA 20 or 50) in the last three candles, and a
   1-minute close passes the last 5-minute candle. Not if RSI is already past 70 (or 30).
2. **breakout:** a 5-minute close beyond the high or low of the last 12 or 24 finished 15-minute
   candles, by at least a tenth of the usual range. Volatility must be at least 1 or 1.25 times its
   average, and the candle must close in its outer quarter.
3. **mean_reversion:** only in a sideways market (ADX under 20 or 25). A 5-minute close outside the
   band (2 or 2.5 standard deviations around 20 candles) with RSI past 30 or 70, then a close back inside.

The setting with the best average result on the older prices is picked, out of those with at least
300 trades there. That is 36 tries on the older prices and 9 on the unseen ones.

## Pass marks

A strategy passes in a market only if **all** of these hold on the unseen prices:

1. At least 600 trades.
2. It made money after costs.
3. The result is unlikely to be luck: under a 5% chance, corrected for the 9 tests.
4. Profit factor above 1.3.
5. At most 5% of 500 sets of random entries do as well. They use the same months, hours,
   directions, stops, targets and costs.
6. Its deepest fall stays under $100.
7. It still makes money with costs 1.5 times as high.
8. It made money in at least two of the three years.
9. It made money on the older prices too.

If nothing passes, that is the answer. The rules won't be adjusted until something passes.
