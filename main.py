# Multi-symbol trend bot for the bars-replay/v1 xStocks race.
#
# Tracks four tokenized stocks minute by minute and holds at most one
# position: the symbol whose fast EMA has crossed above its slow EMA
# with the strongest 15-bar momentum. Exits on a trend break, a hard
# stop, a faded take-profit, or near the end of the window. Paper money
# only; every decision is a pure function of the bars seen so far, so
# both grading runs agree byte for byte.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

FAST = 10
SLOW = 40
MOM_LEN = 15
MOM_MIN = 0.0012
STOP = 0.965
TAKE = 1.055
TRAIL = 0.982
COOLDOWN = 10
SPEND = 0.85
SLIP = 150
END_FLAT = 1420

series = {}       # symbol -> {"closes": [...], "f": ema, "s": ema}
entry_close = None
peak_close = None
cooldown_until = -1


def _ema(prev, value, length):
    if prev is None:
        return float(value)
    k = 2.0 / (length + 1)
    return value * k + prev * (1.0 - k)


def on_batch(state, batch):
    global entry_close, peak_close, cooldown_until
    for symbol in state.symbols:
        close = state.close(symbol)
        if close is None:
            continue
        st = series.setdefault(symbol, {"closes": [], "f": None, "s": None})
        st["closes"].append(close)
        st["f"] = _ema(st["f"], close, FAST)
        st["s"] = _ema(st["s"], close, SLOW)

    scored = state.seq - state.warmup_bars
    held_sym = next(iter(state.positions), None)

    if held_sym is not None:
        held = state.positions[held_sym]
        close = state.close(held_sym)
        st = series.get(held_sym)
        if close is None or st is None:
            return []
        if entry_close is None:
            entry_close = close
            peak_close = close
        if close > peak_close:
            peak_close = close
        if state.warming_up:
            return []
        reason = None
        if st["f"] < st["s"]:
            reason = "trend"
        elif close < entry_close * STOP:
            reason = "stop"
        elif peak_close > entry_close * TAKE and close < peak_close * TRAIL:
            reason = "trail"
        elif scored >= END_FLAT:
            reason = "end"
        if reason is not None:
            entry_close = None
            peak_close = None
            cooldown_until = state.seq + COOLDOWN
            return [{"side": "sell", "symbol": held_sym, "qty": held.qty,
                     "max_slippage_bps": SLIP}]
        return []

    entry_close = None
    peak_close = None
    if state.warming_up or state.seq < cooldown_until or scored >= END_FLAT:
        return []
    best = None
    for symbol, st in series.items():
        closes = st["closes"]
        if len(closes) < SLOW + MOM_LEN:
            continue
        close = closes[-1]
        momentum = close / closes[-1 - MOM_LEN] - 1.0
        if st["f"] > st["s"] and close > st["s"] and momentum > MOM_MIN:
            if best is None or momentum > best[1]:
                best = (symbol, momentum)
    if best is None:
        return []
    symbol = best[0]
    notional = int(state.cash * SPEND)
    room = state.weight_room(symbol)
    if room is not None:
        notional = min(notional, int(room))
    if notional <= 0:
        return []
    return [{"side": "buy", "symbol": symbol,
             "notional_quote_units": notional, "max_slippage_bps": SLIP}]


makefun_bars.run(on_batch)
