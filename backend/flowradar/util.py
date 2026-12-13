from __future__ import annotations

import logging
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
