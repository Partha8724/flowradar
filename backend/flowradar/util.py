from __future__ import annotations

import logging
import math
import time

try:
    import orjson

    def loads(data):  # type: ignore[no-untyped-def]
        return orjson.loads(data)

    def dumps(obj) -> str:  # type: ignore[no-untyped-def]
        return orjson.dumps(obj).decode()

except ImportError:  # pragma: no cover
    import json

    def loads(data):  # type: ignore[no-untyped-def]
        return json.loads(data)

    def dumps(obj) -> str:  # type: ignore[no-untyped-def]
        return json.dumps(obj, separators=(",", ":"))


def now_ms() -> int:
    return int(time.time() * 1000)


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )


def fmt_price(v: float) -> str:
    """A price written the way the web pages write it (web/src/format.ts price()): comma thousands, 2 decimals
    from 1,000, 3 from 10, 4 from 1, 5 from 0.01, else 8, and never 3.84915e-06. Prices under 0.00001 get
    enough decimals to show 3 significant digits."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not v or not math.isfinite(v):
        return "0" if v == 0 else str(v)
    a = abs(v)
    d = 2 if a >= 1000 else 3 if a >= 10 else 4 if a >= 1 else 5 if a >= 0.01 else 8
    if a < 0.00001:
        d = max(d, min(20, -math.floor(math.log10(a)) + 2))
    return f"{v:,.{d}f}"
