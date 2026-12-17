"""Pure helpers for MT5 orders (no MetaTrader5 import, so they can be tested anywhere).

Safety rules, all checked on YOUR PC before anything is sent to the broker:
- trading is OFF unless MT5_TRADING=demo (or =real) is set in mt5_bridge/.env
- MT5_TRADING=demo trades only when the logged-in account IS a demo account
- a real account needs MT5_TRADING=real written by you; nothing in FlowRadar sets it
- every order has a stop-loss, a lot cap (MT5_MAX_LOTS) and a daily order cap (MT5_MAX_ORDERS_DAY)
- only positions opened by FlowRadar (its magic number) are ever changed or closed
"""
from __future__ import annotations

import math

# MetaTrader 5 ACCOUNT_TRADE_MODE values
ACCOUNT_DEMO, ACCOUNT_CONTEST, ACCOUNT_REAL = 0, 1, 2


def account_mode_name(trade_mode: int) -> str:
    return {ACCOUNT_DEMO: "demo", ACCOUNT_CONTEST: "contest", ACCOUNT_REAL: "real"}.get(int(trade_mode), "unknown")


def trading_allowed(setting: str, trade_mode: int) -> tuple[bool, str]:
    """May FlowRadar send orders to this account? (setting = MT5_TRADING from mt5_bridge/.env)"""
    s = (setting or "off").strip().lower()
    mode = account_mode_name(trade_mode)
    if s not in ("demo", "real"):
        return False, "Trading is off in mt5_bridge/.env (MT5_TRADING=off)."
    if mode == "demo":
        return True, "Demo account: trading allowed."
    if s == "real" and mode == "real":
        return True, "REAL account: trading allowed by MT5_TRADING=real."
    return False, f"This is a {mode} account. FlowRadar only trades it if you set MT5_TRADING=real yourself."


def lots_for_risk(risk_money: float, entry: float, stop: float, tick_size: float, tick_value: float,
                  vol_min: float, vol_max: float, vol_step: float, max_lots: float) -> float:
    """Lot size so that a stop-out loses about risk_money. 0 if even the smallest lot would risk more than 2x that."""
    dist = abs(entry - stop)
    if risk_money <= 0 or dist <= 0 or tick_size <= 0 or tick_value <= 0 or vol_step <= 0:
        return 0.0
    loss_per_lot = dist / tick_size * tick_value
    raw = risk_money / loss_per_lot
    lots = math.floor(raw / vol_step + 1e-9) * vol_step
    cap = min(vol_max or lots, max_lots) if max_lots > 0 else (vol_max or lots)
    lots = min(lots, cap)
    if lots < vol_min:
        # the smallest lot is bigger than the risk budget: take it only if it risks at most 2x the budget
        return round(vol_min, 8) if vol_min * loss_per_lot <= 2 * risk_money and vol_min <= cap else 0.0
    return round(lots, 8)


def valid_stops(side: str, price: float, sl: float | None, tp: float | None) -> str:
    """'' if the stop (required) and target are on the right side of the price."""
    if not sl:
        return "Every order needs a stop-loss."
    if side == "BUY" and not sl < price:
        return "A buy's stop-loss must be below the price."
    if side == "SELL" and not sl > price:
        return "A sell's stop-loss must be above the price."
    if tp and ((side == "BUY" and not tp > price) or (side == "SELL" and not tp < price)):
        return "The take-profit is on the wrong side of the price."
    return ""
