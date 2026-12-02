"""Aurora Drift Stocks — a slow trend rider for tokenized US stocks.

Strategy (long only, written from scratch for stocks-race-24h-20261202-0400):
each symbol is judged on its own 1-minute closes. When a symbol shows a fresh
medium-term up-move — its trailing 60-bar return at least +0.50% while its
trailing 240-bar return is not negative — the bot buys up to 50% of equity in
it (at most two symbols held at once), entering in six equal tranches over six
consecutive bars so a single decision is executed gradually instead of at one
open. While holding, the bot tracks the highest close since entry and exits
in six tranches when any of these fires: the trailing 60-bar return falls to
-0.60% or worse, the price trails 1.00% below its post-entry peak, or the
position gains +3.50%. After an exit the symbol rests for 120 bars, and each
symbol is entered at most once per window, so the bot cannot churn on the same
move. No new entries are opened in the last 180 bars of the window.

Why this shape: a full round trip costs about 42 bps (10 bps fee, 5 bps
slippage and pool impact each way), far larger than 1-minute noise, so the bot
only trades moves of a percent or more that develop over hours, and it sizes
each leg at half the account so a single captured trend leg pays for many
round trips. Everything is integer arithmetic on the scaled closes the replay
sends, with no clock, no network, no environment reads and no randomness, so
two runs on the same bars are byte-identical.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ("NVDAX", "QQQX", "SPYX", "TSLAX")

# Signal thresholds, in basis points of price return.
ENTER_R60_BPS = 50      # trailing 60-bar return needed to enter
ENTER_R240_BPS = 0      # trailing 240-bar return must not be negative
EXIT_R60_BPS = -60      # trailing 60-bar return that ends a hold
TRAIL_BPS = 100         # fall from the post-entry peak that ends a hold
TAKE_PROFIT_BPS = 350   # gain on cost that ends a hold

WEIGHT_BPS = 5000       # at most 50% of equity in one symbol (the cap)
MAX_POSITIONS = 2       # at most two symbols held at once
TRANCHES = 6            # equal slices per entry / exit, one per bar
COOLDOWN_BARS = 120     # rest after an exit before the symbol may re-enter
MAX_ENTRIES = 1         # at most one entry per symbol per window
MIN_BARS = 240          # bars of history needed before the first signal
TOTAL_BARS = 1440       # bars in the competition window
ENTRY_CUTOFF = TOTAL_BARS - 180  # no new entries in the last 180 bars
MAX_SLIPPAGE_BPS = 10000

# Rolling close history per symbol (scaled ints, as sent by the replay).
_history = {s: [] for s in SYMBOLS}
# Highest close seen since the current entry, per held symbol.
_peak = {}
# First bar on which a symbol may be entered again, after an exit.
_cool_until = {}
# Entries used per symbol this window.
_entries = {}
# Orders still to emit, per symbol: list of ("buy", notional) / ("sell", qty).
_plan = {}


def _ret_bps(now, then):
    """Return from `then` to `now` in basis points (integer math)."""
    if then <= 0:
        return 0
    return (now - then) * 10000 // then


def _emit_plan(state, orders, exclude=frozenset()):
    """Emit one tranche of every pending plan, first-come first-served.

    Returns the symbols emitted for, so a second call in the same batch does
    not emit a second tranche of the same plan.
    """
    spent = sum(o["notional_quote_units"] for o in orders if o["side"] == "buy")
    emitted = set()
    for symbol in list(_plan.keys()):
        if symbol in exclude:
            continue
        plan = _plan[symbol]
        if not plan:
            del _plan[symbol]
            continue
        kind, amount = plan.pop(0)
        emitted.add(symbol)
        if kind == "buy":
            room = state.cash - spent
            take = amount if amount < room else room
            if take >= 1000000:
                orders.append({"side": "buy", "symbol": symbol,
                               "notional_quote_units": take,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
                spent += take
        else:
            held = state.positions.get(symbol)
            qty = held.qty if held is not None else 0
            take = amount if amount < qty else qty
            if take > 0:
                orders.append({"side": "sell", "symbol": symbol, "qty": take,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})
        if not plan:
            del _plan[symbol]
    return emitted


def _start_plan(symbol, kind, total):
    """Split `total` into TRANCHES near-equal slices, last one taking the rest."""
    per = total // TRANCHES
    plan = [(kind, per)] * (TRANCHES - 1)
    plan.append((kind, total - per * (TRANCHES - 1)))
    _plan[symbol] = plan


def on_batch(state, batch):
    seq = state.seq
    for symbol in SYMBOLS:
        close = state.close(symbol)
        if close is not None:
            _history[symbol].append(close)

    if state.warming_up:
        return []
    if seq < MIN_BARS or seq >= TOTAL_BARS - 1:
        # No decisions on the last batch: its orders would be rejected.
        return []

    orders = []
    emitted = _emit_plan(state, orders)

    for symbol in SYMBOLS:
        if symbol in _plan:
            continue
        hist = _history[symbol]
        if len(hist) < MIN_BARS + 1:
            continue
        close = hist[-1]
        r60 = _ret_bps(close, hist[-61])
        r240 = _ret_bps(close, hist[-241])
        held = state.positions.get(symbol)
        qty = held.qty if held is not None else 0

        if qty > 0:
            peak = _peak.get(symbol, close)
            if close > peak:
                peak = close
                _peak[symbol] = peak
            cost = held.cost
            value = state.value(symbol, qty)
            ret_bps = (value - cost) * 10000 // cost if cost > 0 else 0
            trail_bps = (peak - close) * 10000 // peak if peak > 0 else 0
            if r60 <= EXIT_R60_BPS or trail_bps >= TRAIL_BPS or ret_bps >= TAKE_PROFIT_BPS:
                _start_plan(symbol, "sell", qty)
                _cool_until[symbol] = seq + COOLDOWN_BARS
                _peak.pop(symbol, None)
        else:
            held_count = sum(1 for s in SYMBOLS if (state.positions.get(s) is not None and state.positions[s].qty > 0) or s in _plan and _plan[s] and _plan[s][0][0] == "buy")
            if held_count >= MAX_POSITIONS:
                continue
            if seq < _cool_until.get(symbol, -1):
                continue
            if _entries.get(symbol, 0) >= MAX_ENTRIES:
                continue
            if seq > ENTRY_CUTOFF:
                continue
            if r60 >= ENTER_R60_BPS and r240 >= ENTER_R240_BPS:
                target = WEIGHT_BPS * state.equity // 10000
                if target >= 1000000:
                    _start_plan(symbol, "buy", target)
                    _entries[symbol] = _entries.get(symbol, 0) + 1
                    _peak[symbol] = close

    _emit_plan(state, orders, exclude=emitted)
    return orders


makefun_bars.run(on_batch)
