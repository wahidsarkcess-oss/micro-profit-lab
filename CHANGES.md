# Changes since the plan was written

## December 28, 2026, before the unseen prices were opened

**The clock of the EUR/USD and gold prices was an hour off in summer.** HistData says its times are
fixed at UTC-5 all year. The price check showed otherwise: the prices matched the European Central
Bank's daily rate at 13:10 London time all year, and the trading week opened at the same hour in
summer and winter. Its clock runs 5 hours behind London's, summer time included. So the trading
hours in the plan (06:00 to 20:00 UTC) were applied an hour early in summer.

- Fixed in `lab/sources.py`. The price check now compares summer, winter and every year on its own.
- The older prices have to be tested again, because their results came from the wrong clock. In that
  first run, all 36 tries lost money. Those results are kept in `results/older-first-run.json`.
- No rule, cost, setting or pass mark was changed.

Also known: HistData's file for November 2026 stops on November 13, so EUR/USD and gold end there.
Ethereum runs to November 30.
