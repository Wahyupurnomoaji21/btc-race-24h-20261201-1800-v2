# btc-race-24h-20261201-1800-v2

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800-v2)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/Wahyupurnomoaji21/btc-race-24h-20261201-1800-v2/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800-v2)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/Wahyupurnomoaji21/btc-race-24h-20261201-1800-v2/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800-v2)

A twin-leg swing rider for make.fun's "Race a BTC trading bot live for
24 hours" bounty ($100 in USDC, top 50). It trades Coinbase Wrapped
BTC against USDC on 1-minute on-chain bars, starting with $1,000 of
paper money, long only, no leverage. This is the v2 rebuild: v1 caught
one leg of the dev window for +$30.76; v2 catches two legs for +$61.74.

## Strategy

Scouting the frozen dev window showed the move arrives as a few long
grinding legs separated by slow pullbacks, under heavy 1-minute noise.
A full-size round trip costs about 26 bps (4 bps fee + 2 bps slippage
+ ~7 bps of price impact per leg), so chasing every wiggle is a losing
game. This bot takes at most two high-quality legs, both all-in:

- **Leg 1 (main):** buy the recovery out of the opening dip — either
  the close breaks the 20-bar high with a 20-bar return of at least
  **+20 bps**, or it crosses back above its 12-bar EMA with the same
  momentum. Exit on a fixed **+500 bps** take-profit from the fill
  price, a **−400 bps** stop, or a **300 bps** trailing stop off the
  running peak close. If still flat after bar 1000, the momentum
  requirement relaxes to 0 so a flat race window still produces the
  one trade the guardrails need.
- **Leg 2 (dip, at most once, only after leg 1 sold):** buy the deep
  pullback — close at least **160 bps** under the 120-bar high, with
  the close above both of the two prior closes. Exit on **+120 bps**,
  **−180 bps**, or the same 300 bps trailing stop.
- **Cooldown:** 3 bars after any sell before a new entry.

All decisions use integer arithmetic on bar closes (EMA12 kept as a
scaled integer). No clock, no network, no files, no randomness; the
entry price is read from the harness fill, so exits are measured from
what was actually paid.

## Local results (dev window, `grade-local`)

| Item | Value |
| --- | --- |
| Net PnL | **+$61.74** |
| Trades | 4 (2 round trips, win rate 1.00) |
| Max drawdown | 0.81% |
| Fees | $1.66 |
| Net PnL at 2x fees | **+$60.04** |

Robustness: per-240-bar block equity delta on the dev window is
+12.28 / +7.33 / +17.54 / +12.53 / 0.00 / +12.06 (median **+$12.17**),
and the same bot on the unrelated 4h surrogate window scores **+$2.59**
(1 trade, 2.27% max drawdown, PnL at 2x fees +$1.78). Two runs of
`grade-local` produce byte-identical action logs.

## Run

Python 3.13, standard library only. The kit's `sdk/makefun_bars.py`
shim is vendored byte-for-byte under `vendor/`; `main.py` speaks the
`agent-fun/bars-replay/v1` protocol on stdin/stdout.
