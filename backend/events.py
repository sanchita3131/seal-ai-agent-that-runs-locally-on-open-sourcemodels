"""Tiny async broadcast bus. Every subsystem (router, models, tools, netguard,
sandbox, kb) publishes structured events here; the SSE endpoint fans them out to
the dashboard. Nothing in this file ever touches the network."""
from __future__ import annotations

import asyncio
import json
import time
from collections import deque

_bus: list[asyncio.Queue] = []
# keep a bounded tail so late joiners can replay a little history
HISTORY: deque[dict] = deque(maxlen=500)
_seq = 0


def subscribe() -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=1000)
    _bus.append(q)
    return q


def unsubscribe(q: asyncio.Queue):
    if q in _bus:
        _bus.remove(q)


def publish(evt: str, **payload):
    """evt: type name, e.g. 'router.decision'. payload: json-serializable fields."""
    global _seq
    _seq += 1
    rec = {"evt": evt, "seq": _seq, "ts": round(time.time(), 3),
           "t": time.strftime("%H:%M:%S"), **payload}
    HISTORY.append(rec)
    line = json.dumps(rec)
    dead = []
    for q in _bus:
        try:
            q.put_nowait(line)
        except asyncio.QueueFull:
            dead.append(q)
    for q in dead:
        unsubscribe(q)


def history() -> list[dict]:
    return list(HISTORY)
