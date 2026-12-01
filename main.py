"""Twin-leg swing rider for the cbBTC 24h race (agent-fun/bars-replay/v1).

Idea, from scouting the frozen dev window (1,440 one-minute cbBTC bars):
the window trends up overall (+287 bps) but the move arrives as a few
long grinding legs separated by slow pullbacks, with heavy 1-minute
noise on top. Chasing every 1-minute wiggle loses about 26 bps per
round trip to fees, slippage and impact, so this bot only takes two
high-quality legs, both all-in, long only:

  Leg 1 ("main"): buy the recovery out of the opening dip. Either the
  close breaks the 20-bar high with a positive 20-bar return, or it
  crosses back above its 12-bar EMA with a positive 20-bar return.
  Exit on a fixed +500 bps take-profit from the fill price, a -400 bps
  stop, or a 300 bps trailing stop off the running peak close.
  A late fallback (after bar 1000, still flat) relaxes the momentum
  requirement so a flat race window still produces the one trade the
  guardrails need.

  Leg 2 ("dip", at most once, only after leg 1 sold): buy the deep
  pullback -- close at least 160 bps under the 120-bar high, with the
  close above both of the two prior closes, confirming the bounce.
  Exit on +120 bps, -180 bps, or the same 300 bps trailing stop.

Everything is integer arithmetic on the bar closes (EMA12 kept as a
scaled integer), seeded only by the bar stream itself: no clock, no
network, no files, no randomness. The bot reads its entry price from
the harness fill (batch fills carry the exact fill price), so the
take-profit and stop are measured from what was actually paid.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
BPS = 10_000
MAX_SLIP_BPS = 250

# Leg 1 (main) parameters, in basis points.
MAIN_LOOKBACK = 20
MAIN_MOM_BPS = 20
MAIN_TAKE_BPS = 500
MAIN_STOP_BPS = 400
MAIN_TRAIL_BPS = 300
MAIN_LATE_BAR = 1000

# Leg 2 (dip rebuy) parameters, in basis points.
DIP_LOOKBACK = 120
DIP_DEPTH_BPS = 160
DIP_TAKE_BPS = 120
DIP_STOP_BPS = 180
DIP_TRAIL_BPS = 300

COOLDOWN_BARS = 3
MIN_HISTORY = 60


class Rider:
    """Per-run state: the close history and the open leg, if any."""

    def __init__(self):
        self.closes = []
        self.ema12 = None
        self.ema12_prev = None
        self.peak = None
        self.entry = None
        self.leg = None
        self.buys = 0
        self.dip_done = False
        self.cooldown = 0
        self.pending_buy = False

    def note_close(self, close):
        self.ema12_prev = self.ema12
        if self.ema12 is None:
            self.ema12 = close
        else:
            # EMA12 with k = 2/13, integer arithmetic: (2*close + 11*ema) // 13.
            self.ema12 = (2 * close + 11 * self.ema12) // 13
        self.closes.append(close)

    def note_fills(self, fills):
        for fill in fills:
            if fill.get("symbol") != SYMBOL or fill.get("status") != "filled":
                continue
            if fill.get("side") == "buy":
                self.entry = int(fill["price"])
                self.peak = int(fill["price"])
                self.pending_buy = False
                if self.leg == "dip":
                    self.dip_done = True
                self.buys += 1
            elif fill.get("side") == "sell":
                self.entry = None
                self.peak = None
                self.leg = None
                self.cooldown = COOLDOWN_BARS

    def ret_bps(self, bars_back):
        closes = self.closes
        if len(closes) <= bars_back:
            return None
        now = closes[-1]
        then = closes[-1 - bars_back]
        return (now - then) * BPS // then

    def main_buy_signal(self):
        closes = self.closes
        if len(closes) < MIN_HISTORY + 1:
            return False
        mom = self.ret_bps(MAIN_LOOKBACK)
        if mom is None:
            return False
        need = MAIN_MOM_BPS
        if len(closes) - 1 >= MAIN_LATE_BAR and self.buys == 0:
            need = 0
        if mom < need:
            return False
        # Breakout: close above every close of the previous 20 bars.
        if closes[-1] > max(closes[-1 - MAIN_LOOKBACK:-1]):
            return True
        # Recovery: close crosses back above its 12-bar EMA.
        if (
            self.ema12 is not None
            and self.ema12_prev is not None
            and closes[-2] <= self.ema12_prev
            and closes[-1] > self.ema12
        ):
            return True
        return False

    def dip_buy_signal(self):
        closes = self.closes
        if len(closes) < DIP_LOOKBACK + 1 or self.dip_done:
            return False
        high = max(closes[-DIP_LOOKBACK - 1:])
        # At least 160 bps under the 120-bar high, with the close up on
        # both the previous bar and the bar before it (a bounce off the
        # dip; the bottom itself is jagged, so this is not a strict
        # two-rise chain -- the close only has to beat both prior closes).
        if closes[-1] * BPS > high * (BPS - DIP_DEPTH_BPS):
            return False
        return closes[-1] > closes[-2] and closes[-1] > closes[-3]

    def sell_signal(self):
        closes = self.closes
        if self.entry is None or self.leg is None:
            return False
        close = closes[-1]
        if close > self.peak:
            self.peak = close
        if self.leg == "main":
            take, stop, trail = MAIN_TAKE_BPS, MAIN_STOP_BPS, MAIN_TRAIL_BPS
        else:
            take, stop, trail = DIP_TAKE_BPS, DIP_STOP_BPS, DIP_TRAIL_BPS
        if close * BPS >= self.entry * (BPS + take):
            return True
        if close * BPS <= self.entry * (BPS - stop):
            return True
        if (self.peak - close) * BPS >= trail * self.peak:
            return True
        return False


_RIDER = Rider()


def on_batch(state, batch):
    bar = None
    for candidate in batch.get("bars", []):
        if candidate.get("symbol") == SYMBOL:
            bar = candidate
            break
    if bar is not None:
        _RIDER.note_close(int(bar["c"]))
    _RIDER.note_fills(batch.get("fills", []))
    if state.warming_up or bar is None:
        return []
    if _RIDER.cooldown > 0:
        _RIDER.cooldown -= 1
    holding = state.positions.get(SYMBOL)
    if holding is not None and holding.qty > 0:
        if _RIDER.entry is None:
            # Position open but no fill seen (e.g. resumed run): anchor
            # the leg to the latest close so exits still work.
            _RIDER.entry = _RIDER.closes[-1]
            _RIDER.peak = _RIDER.closes[-1]
            _RIDER.leg = "main"
        if _RIDER.sell_signal():
            return [
                {
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": holding.qty,
                    "max_slippage_bps": MAX_SLIP_BPS,
                }
            ]
        return []
    if _RIDER.cooldown > 0 or state.cash <= 0:
        return []
    leg = None
    if _RIDER.buys == 0 and _RIDER.main_buy_signal():
        leg = "main"
    elif _RIDER.buys >= 1 and _RIDER.dip_buy_signal():
        leg = "dip"
    if leg is None:
        return []
    _RIDER.leg = leg
    _RIDER.pending_buy = True
    return [
        {
            "side": "buy",
            "symbol": SYMBOL,
            "notional_quote_units": state.cash,
            "max_slippage_bps": MAX_SLIP_BPS,
        }
    ]


makefun_bars.run(on_batch)
