# Leader-hold bot for the bars-replay/v1 xStocks race.
#
# Four tokenized stocks are replayed minute by minute with paper money.
# Chasing every wiggle loses to fees and impact, so this bot trades
# once: four hours in, it averages each symbol's return since the open
# sampled at bars 120, 180 and 240, buys the leader with 95% of the
# cash, and holds it. It exits only on a 6% fall from entry or near the
# end of the window. Every decision is a pure function of the bars seen
# so far, so both grading runs agree byte for byte.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

DECIDE = 240                 # scored bar at which the leader is bought
CHECKS = (120, 180, 240)     # bars whose returns are averaged
SPEND = 0.95                 # share of cash committed
STOP = 0.94                  # disaster stop: exit 6% below entry
SLIP = 150                   # max slippage tolerance, bps
END_FLAT = 1420              # flatten once this many scored bars passed

closes = {}
entry_close = None


def on_batch(state, batch):
    global entry_close
    for symbol in state.symbols:
        close = state.close(symbol)
        if close is not None:
            closes.setdefault(symbol, []).append(close)
    scored = state.seq - state.warmup_bars

    if state.positions:
        symbol, held = next(iter(state.positions.items()))
        close = state.close(symbol)
        if close is None:
            return []
        if entry_close is None:
            entry_close = close
        if state.warming_up:
            return []
        if close < entry_close * STOP or scored >= END_FLAT:
            entry_close = None
            return [{"side": "sell", "symbol": symbol, "qty": held.qty,
                     "max_slippage_bps": SLIP}]
        return []

    entry_close = None
    if state.warming_up or scored != DECIDE:
        return []
    best = None
    for symbol, series in closes.items():
        if len(series) <= CHECKS[-1]:
            continue
        avg = sum(series[c] / series[0] - 1 for c in CHECKS) / len(CHECKS)
        if best is None or avg > best[1]:
            best = (symbol, avg)
    if best is None:
        return []
    notional = int(state.cash * SPEND)
    room = state.weight_room(best[0])
    if room is not None:
        notional = min(notional, int(room))
    if notional <= 0:
        return []
    return [{"side": "buy", "symbol": best[0],
             "notional_quote_units": notional, "max_slippage_bps": SLIP}]


makefun_bars.run(on_batch)
