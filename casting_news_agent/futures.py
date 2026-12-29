"""Pick the actively traded contract behind a Yahoo continuous futures symbol.

Yahoo's ``ALI=F`` style symbols are stitched: the newest price is the active contract while the
history is the expiring one, which trades at a different level. Comparing the two invents a move
(aluminium showed -8.6% on a -3.0% day). Reading one dated contract, e.g. ``ALIH27.CMX``, keeps
every bar comparable.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, time, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

Fetcher = Callable[[str], bytes]
NY = ZoneInfo("America/New_York")
SESSION_END = time(17, 0)          # COMEX closes at 17:00 New York; the bar is final after that
MONTH_CODES = "FGHJKMNQUVXZ"
CONTRACTS = {"ALI=F": ("ALI", "CMX"), "HG=F": ("HG", "CMX"), "HRC=F": ("HRC", "CMX")}
MONTHS_AHEAD = 6
VOLUME_SESSIONS = 5                # the active contract has the most volume over these sessions


def candidates(symbol: str, now: datetime) -> list[str]:
    """Dated contracts for a continuous symbol, nearest first; empty for symbols that are not stitched."""
    if symbol not in CONTRACTS:
        return []
    root, exchange = CONTRACTS[symbol]
    start = now.astimezone(NY)
    months = [divmod(start.year * 12 + start.month - 1 + k, 12) for k in range(MONTHS_AHEAD)]
    return [f"{root}{MONTH_CODES[m]}{y % 100:02d}.{exchange}" for y, m in months]


def daily_url(contract: str) -> str:
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{contract}?range=1mo&interval=1d"


def settled_bars(data: bytes, now: datetime) -> list[tuple[str, float, float]]:
    """Daily chart JSON -> [(New York date, close, volume)] oldest first, without the session still trading."""
    result = json.loads(data)["chart"]["result"][0]
    quote = result["indicators"]["quote"][0]
    volumes = quote.get("volume") or [0] * len(quote["close"])
    out: dict[str, tuple[float, float]] = {}
    for ts, close, volume in zip(result.get("timestamp") or [], quote["close"], volumes):
        day = datetime.fromtimestamp(ts, tz=NY).date()
        if close is not None and now >= datetime.combine(day, SESSION_END, tzinfo=NY):
            out[day.isoformat()] = (float(close), float(volume or 0))
    return [(d, *v) for d, v in sorted(out.items())]


def active_contract(symbol: str, fetch: Fetcher, now: datetime | None = None) -> tuple[str, list[tuple[str, float]]] | None:
    """(contract, settled closes oldest first) of the most traded contract, or None when unknown."""
    now = now or datetime.now(timezone.utc)
    best: tuple[float, str, list[tuple[str, float]]] | None = None
    since = (now - timedelta(days=VOLUME_SESSIONS * 2)).astimezone(NY).date().isoformat()  # skip contracts that stopped trading
    for contract in candidates(symbol, now):
        try:
            bars = settled_bars(fetch(daily_url(contract)), now)
        except Exception as exc:  # a month that isn't listed yet, or a network error
            log.debug("futures %s: %s", contract, exc)
            continue
        volume = sum(v for _, _, v in bars[-VOLUME_SESSIONS:])
        if len(bars) > 1 and bars[-1][0] >= since and volume > 0 and (best is None or volume > best[0]):
            best = (volume, contract, [(d, c) for d, c, _ in bars])
    if best is None:
        return None
    log.info("futures %s -> %s", symbol, best[1])
    return best[1], best[2]
