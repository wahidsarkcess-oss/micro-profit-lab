# The plan, written before any result

Written December 28, 2026. `plan.json` holds the same figures for the program. A fingerprint of the
plan and the code is saved with every result, and the newer prices only open if it still matches.
Any change after this goes in [CHANGES.md](CHANGES.md).

**The question:** does holding the strongest of 15 big coins, for weeks at a time, beat simply
buying Bitcoin and holding it, after costs?

This is a look at the past with pretend money. There is no account, no key and no order.

## Which coins

Choosing from today's biggest coins would be cheating, because they are the ones that did well.
So the 15 are chosen again every week, from what was known that evening:

- Every coin that Binance ever listed against USDT is included, also those it later removed.
- The 15 are the ones with the most money traded on a usual day (the middle day of the last 90).
- A coin needs 90 days in a row of trading first. If trading stops for even a day, it starts again
  as a new coin. That also covers a name that was given to a different coin, such as LUNA.
- Left out: dollar and other currency coins, gold coins, wrapped copies and leveraged tokens (the
  list is in `plan.json`), and anything that moves under 0.7% on a usual day, which acts like one. Company shares sold as tokens are left out too
  (added before any result, see [CHANGES.md](CHANGES.md)).

What bias is left: Binance chose which coins to list, and only coins priced in USDT there count.
A coin that failed before Binance listed it is missing, but it couldn't have been bought there either.
"Biggest" means most traded, not most valuable.

## The rule

1. Each week, on Sunday at midnight UTC, one quarter of the money is up for a new choice.
2. If Bitcoin closed under its 200-day average, that quarter goes into cash for four weeks.
3. Otherwise it buys the strongest coins of the 15, in equal parts, and holds them for four weeks.
   Strongest means the biggest gain over the last 4 or 12 weeks.

So something is checked weekly, and each choice is held for four weeks. In the first week all four
quarters buy. Cash earns nothing.

**Four settings are tried**, on the older prices only: gain over 4 or 12 weeks, holding 3 or 5 coins.
The one with the best weekly result for its ups and downs (Sharpe ratio) is picked.

## Prices

| | Older prices | Newer prices |
|---|---|---|
| Days | The first Monday with 15 coins to choose from, to January 2, 2022 | January 3, 2022 to November 29, 2026 |
| Used for | Trying the 4 settings, picking one | One test of the picked setting, once |

Daily prices from Binance's public files, compared with Coinbase's.

**How unseen are the newer prices?** Not fully.

- Eight earlier rules were tested on Bitcoin and Ethereum in the bot's own project. Prices up to March
  2024 were used to tune them, and later ones were opened once per rule. So for those two coins, no
  stretch is new. The rule that waits in cash rests on Bitcoin, so it is the least independent part.
- The other coins, and the question of which coin was strongest, haven't been tested here before.
- Claude wrote this rule and knows roughly how the big coins moved in these years. The rule is a
  well-known one with its usual round figures, not one shaped on these prices.

Only prices from after today are really unseen. A pass here would have to be repeated on those.

## Costs

| | Fee | Slippage | Together, each way |
|---|---|---|---|
| Bitcoin, Ethereum | 0.10% | 0.10% | 0.20% |
| Other coins | 0.10% | 0.25% | 0.35% |

The fee is Binance's normal one. The slippage is an estimate, on the high side for coins this busy.
A coin that stops trading while held is sold at its last price less 10%.

## What it is compared with

- Holding Bitcoin, bought on the first day.
- Bitcoin with the same cash rule, to see whether picking coins adds anything.
- Holding all 15 equally, with and without the cash rule.
- 5,000 accounts that pick at random from the same 15 on the same dates, and are in cash on the same
  dates. This is compared before costs, because random picks trade more.

## Pass marks

It passes only if **all** of these hold on the newer prices, after costs:

1. It ended with more money than holding Bitcoin.
2. It ended with more than Bitcoin with the same cash rule.
3. It ended with more than holding all 15 equally.
4. Its worst drop was no deeper than Bitcoin's.
5. It was ahead of Bitcoin in at least 3 of the 5 years (2026 runs to November).
6. It is still ahead of Bitcoin when its best year is taken out.
7. It is still ahead of Bitcoin when the coin that earned most is banned from the start.
8. At most 5% of the random accounts did as well.
9. It is still ahead of Bitcoin when costs are doubled for both.
10. It is still ahead of Bitcoin when both trade a day late.
11. At least 3 of the 4 quarters are ahead of Bitcoin, so the starting week doesn't decide it.
12. The picked setting beat holding Bitcoin on the older prices too.
13. The lead is unlikely to be luck: when its weeks are reshuffled 10,000 times in blocks of 8, at
    least 90% of the histories still end ahead of Bitcoin.

**The answer** is YES if all are met, NO if any of 1 to 12 is missed, and NOT PROVEN if only the last
one is. NOT PROVEN is not a pass.

## What this test can and can't show

- Five years of four-week choices is about 64 separate rounds, and big coins mostly move together.
  That is not much. A small real lead over Bitcoin would look the same as luck here, so "no" can also
  mean "too small to see". The results say how big a lead this much history could show.
- The comparison with random picks is sharper, because both sides ride the same market.
- A pass would mean the idea earned a trial with pretend money, not that it makes profits.

Nothing gets adjusted after the newer prices are opened. If it fails, that is the answer.
