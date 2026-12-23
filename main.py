"""Solana 1H paper bot: trend-quality rotation, top five only.

Paper money only, deterministic, long-only, no lookahead. Each symbol is
scored by a blend of its 8-bar and 24-bar returns, penalised by hourly
volatility, so a smooth climb outranks a jumpy one of the same size. Only
the five best scores are held. Gross exposure follows market breadth: when
most symbols trend up the book is nearly full, when most fall it shrinks to
a quarter, because in a 72-hour window the drawdown avoided is usually
worth more than the last winner chased. Weights are inverse-volatility
inside the top five, capped per name, and the cap-clipped excess is handed
to the uncapped names instead of sitting in cash.

Rotation is two-step on purpose: sells go out on the rebalance bar and the
buys they fund are queued for the next bar, since sell proceeds cannot fund
same-reply buys under the harness. A catastrophe stop runs every bar.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

TOP_N = 5               # names held at most
REBALANCE_EVERY = 8     # bars between target refreshes
BAND = 0.04             # no-trade band, fraction of equity
MAX_WEIGHT = 0.24       # under the 25% per-name harness cap
STOP = -0.10            # catastrophe stop vs average cost
SLIPPAGE_CAP_BPS = 300
MIN_NOTIONAL = 2_000_000  # 2 USDC in quote units, above the 1 USDC floor
VOL_PENALTY = 0.8       # score haircut per unit of hourly volatility

history = {}            # symbol -> [close, ...] in arrival order
queued_buys = {}        # symbol -> target weight, executed next bar
opened = False


def window_return(hist, bars):
    """Return over the last `bars` closes, or None without enough history."""
    if len(hist) <= bars or hist[-1 - bars] <= 0:
        return None
    return hist[-1] / hist[-1 - bars] - 1.0


def hourly_vol(hist, bars=16):
    seg = hist[-(bars + 1):]
    if len(seg) < 5:
        return None
    steps = [math.log(seg[i] / seg[i - 1]) for i in range(1, len(seg)) if seg[i - 1] > 0]
    if len(steps) < 4:
        return None
    mean = sum(steps) / len(steps)
    return math.sqrt(sum((s - mean) ** 2 for s in steps) / len(steps))


def score_symbol(hist):
    """Trend quality: fast+slow momentum, taxed for jumpiness."""
    fast = window_return(hist, 8)
    if fast is None:
        return None
    slow = window_return(hist, 24)
    trend = 0.6 * fast + 0.4 * slow if slow is not None else fast
    vol = hourly_vol(hist) or 0.01
    return trend - VOL_PENALTY * vol, vol


def gross_exposure(scores):
    """Breadth dial: share of symbols with a positive score sets exposure."""
    if not scores:
        return 0.0
    breadth = sum(1 for s, _ in scores.values() if s > 0) / len(scores)
    if breadth >= 0.6:
        return 0.98
    if breadth >= 0.45:
        return 0.75
    if breadth >= 0.3:
        return 0.5
    return 0.25


def cap_and_redistribute(weights):
    """Clip at MAX_WEIGHT, handing the excess to uncapped names pro rata."""
    for _ in range(len(weights)):
        excess = sum(w - MAX_WEIGHT for w in weights.values() if w > MAX_WEIGHT)
        if excess <= 0:
            break
        weights = {s: min(MAX_WEIGHT, w) for s, w in weights.items()}
        uncapped = {s: w for s, w in weights.items() if w < MAX_WEIGHT}
        room = sum(uncapped.values())
        if not uncapped or room <= 0:
            break
        for s in uncapped:
            weights[s] += excess * uncapped[s] / room
    return {s: min(MAX_WEIGHT, w) for s, w in weights.items()}


def target_weights(symbols):
    scores = {}
    for sym in symbols:
        got = score_symbol(history.get(sym, []))
        if got is not None:
            scores[sym] = got
    if not scores:
        return {}
    ranked = sorted(scores.items(), key=lambda kv: -kv[1][0])
    leaders = [(s, v) for s, v in ranked[:TOP_N] if v[0] > -0.06]
    if not leaders:                      # everything ugly: hold the least bad
        leaders = ranked[:1]
    gross = gross_exposure(scores)
    raw = {}
    for sym, (score, vol) in leaders:
        conviction = 1.0 + max(-0.4, min(0.8, 2.0 * score))
        raw[sym] = conviction / max(vol, 0.002)
    total = sum(raw.values())
    return cap_and_redistribute({s: gross * w / total for s, w in raw.items()})


def held_values(state):
    out = {}
    for sym, pos in state.positions.items():
        if pos.qty > 0:
            out[sym] = state.value(sym, pos.qty)
    return out


def buy_orders(state, targets, skip):
    orders, cash = [], state.cash
    for sym in sorted(targets):
        if sym in skip:
            continue
        have = held_values(state).get(sym, 0)
        want = int(targets[sym] * state.equity) - have
        spend = min(want, state.weight_room(sym), int(cash * 0.995))
        if spend >= MIN_NOTIONAL:
            orders.append({"side": "buy", "symbol": sym,
                           "notional_quote_units": spend,
                           "max_slippage_bps": SLIPPAGE_CAP_BPS})
            cash -= spend
    return orders


def on_batch(state, batch):
    global opened, queued_buys
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up or state.equity <= 0:
        return []
    symbols = sorted(state.symbols)
    held = held_values(state)

    # Catastrophe stops first, any bar.
    orders, stopped = [], set()
    for sym, value in held.items():
        cost = state.positions[sym].cost
        if cost > 0 and value / cost - 1.0 <= STOP:
            orders.append({"side": "sell", "symbol": sym,
                           "qty": state.positions[sym].qty,
                           "max_slippage_bps": SLIPPAGE_CAP_BPS})
            stopped.add(sym)
            queued_buys.pop(sym, None)
    if orders:
        return orders[:16]

    # Buys queued by the last rebalance, funded by its sells.
    if queued_buys:
        targets, queued_buys = queued_buys, {}
        return buy_orders(state, targets, stopped)[:16]

    if not opened:
        # Opening book: equal weight across everything tradable, so the
        # first day is never spent sitting in cash waiting for history.
        tradable = [s for s in symbols if state.close(s) is not None]
        if tradable:
            opened = True
            each = 0.98 / len(tradable)
            return buy_orders(state, {s: each for s in tradable}, stopped)[:16]
        return []

    seq = state.seq - state.warmup_bars
    if seq == 0 or seq % REBALANCE_EVERY != 0:
        return []
    targets = target_weights(symbols)
    if not targets:
        return []
    queued = {}
    for sym in symbols:
        if sym in stopped:
            continue
        target_value = targets.get(sym, 0.0) * state.equity
        current = held.get(sym, 0)
        drift = (target_value - current) / state.equity
        if drift < -BAND and current > 0:
            sell_value = min(current, int(-drift * state.equity))
            qty = state.positions[sym].qty
            sell_qty = qty if sell_value >= 0.97 * current else qty * sell_value // current
            if sell_qty > 0:
                orders.append({"side": "sell", "symbol": sym, "qty": sell_qty,
                               "max_slippage_bps": SLIPPAGE_CAP_BPS})
        elif drift > BAND:
            queued[sym] = targets[sym]
    queued_buys = queued
    if not orders and queued_buys:       # pure add: no need to wait a bar
        targets, queued_buys = queued_buys, {}
        return buy_orders(state, targets, stopped)[:16]
    return orders[:16]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
