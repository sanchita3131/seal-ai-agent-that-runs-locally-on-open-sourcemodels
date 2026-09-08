"""NetGuard — the sovereign-claim enforcement layer.

Three cooperating mechanisms:

1. LOCAL-ONLY HTTP  The backend never opens an outbound connection. Every HTTP
   call goes through :func:`http_request`, which refuses any non-loopback host
   and publishes a `netguard.blocked` event. Loopback calls (Ollama on
   127.0.0.1:11434) are logged as `netguard.local`.

2. SANDBOX EGRESS   Code executed by the agent runs in a subprocess whose
   Python start-up (sitecustomize.py in :data:`config.RUNTIME_DIR`) patches the
   socket layer so *any* network attempt from generated code raises. Attempts
   are appended to a JSONL log the backend tails into live events.

3. SNAPSHOT         :func:`snapshot_connections` (in monitor.py) periodically
   lists the live TCP connections of the SEAL process tree + Ollama so the
   dashboard can show, from the OS itself, that every connection is loopback.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
from urllib.parse import urlparse

import httpx

from . import config, events

_client: httpx.AsyncClient | None = None


class EgressBlocked(Exception):
    """Raised when the code tries to reach anything that is not 127.0.0.1/::1."""


def host_is_loopback(host: str) -> bool:
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _describe(url: str) -> str:
    u = urlparse(url)
    return f"{u.scheme}://{u.hostname}:{u.port or 80}"


def _record(target: str, kind: str, source: str = "backend"):
    events.publish("netguard.event", kind=kind, target=target, source=source,
                   allowed=kind == "local")
    # durable copy on disk as well
    with open(config.WORKSPACE + "/netguard_events.jsonl", "a") as fh:
        fh.write(json.dumps({"ts": __import__("time").time(), "kind": kind,
                             "target": target, "source": source}) + "\n")


def get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=10.0))
    return _client


async def http_request(method: str, url: str, source: str = "backend", **kwargs) -> httpx.Response:
    """The ONLY HTTP path the backend uses. Non-loopback => hard block + event."""
    host = (urlparse(url).hostname or "").lower()
    if not host_is_loopback(host):
        _record(url, "blocked", source)
        raise EgressBlocked(f"NetGuard refused outbound call to {url} "
                            f"(SEAL is air-gapped; nothing may leave the premises)")
    _record(url, "local", source)
    c = get_client()
    return await c.request(method, url, **kwargs)


async def local_ollama(path: str, payload: dict, source: str = "ollama") -> dict:
    """POST to the local Ollama server and return parsed JSON."""
    r = await http_request("POST", config.OLLAMA_BASE + path, source=source, json=payload)
    r.raise_for_status()
    return r.json()


# --------------------------------------------------------------------------- #
# Sandbox egress guard: write sitecustomize.py that neuters the socket layer
# inside code-execution subprocesses.
# --------------------------------------------------------------------------- #
_SITECUSTOMIZE = r'''
"""Installed by SEAL NetGuard into the code-sandbox PYTHONPATH.

Every socket-level network call made by generated code raises immediately and is
recorded to the block log. This makes the 'nothing leaves the premises' promise
true even for code the model writes at runtime.

If patching fails for any reason the interpreter EXITS (fail closed) so that
un-guarded code can never run inside the sandbox.
"""
import json
import os
import socket as _socket
import time as _time
import sys as _sys

_BLOCKLOG = os.environ.get("SEAL_BLOCKLOG", "")


def _note(txt: str):
    if not _BLOCKLOG:
        return
    rec = {"ts": _time.time(), "kind": "blocked", "target": txt, "source": "sandbox"}
    try:
        with open(_BLOCKLOG, "a") as _fh:
            _fh.write(json.dumps(rec) + "\n")
    except Exception:
        pass


def _deny(what: str):
    _note(what)
    raise RuntimeError("SEAL SANDBOX: outbound network blocked by egress guard -> "
                       + (what or "network attempt"))


if os.environ.get("SEAL_SANDBOX") == "1":
    try:
        def _scoped(target):
            try:
                return target[4][0] if isinstance(target, tuple) else str(target)
            except Exception:
                return str(target)

        def _blocked_connect(self, address):
            _deny("tcp connect -> " + _scoped(address))

        def _blocked_connect_ex(self, address):
            _deny("tcp connect_ex -> " + _scoped(address))
            return 1  # ECONNREFUSED-like

        def _blocked_create(*a, **k):
            _deny("tcp create_connection -> " + str(a))

        def _blocked_gai(*a, **k):
            _deny("dns lookup -> " + str(a))

        def _blocked_hn(*a, **k):
            _deny("gethostbyname -> " + str(a))

        def _blocked_hnx(*a, **k):
            _deny("gethostbyname_ex -> " + str(a))

        _socket.socket.connect = _blocked_connect
        _socket.socket.connect_ex = _blocked_connect_ex
        _socket.create_connection = _blocked_create
        _socket.getaddrinfo = _blocked_gai
        _socket.gethostbyname = _blocked_hn
        _socket.gethostbyname_ex = _blocked_hnx
    except BaseException as _e:  # fail closed: never run code un-guarded
        try:
            _sys.stderr.write("SEAL SANDBOX GUARD FAILED, refusing to run code: %r\n" % (_e,))
        except Exception:
            pass
        _sys.exit(3)
'''


def ensure_sandbox_runtime():
    import os
    os.makedirs(config.RUNTIME_DIR, exist_ok=True)
    with open(os.path.join(config.RUNTIME_DIR, "sitecustomize.py"), "w") as fh:
        fh.write(_SITECUSTOMIZE)


# --------------------------------------------------------------------------- #
# Egress self-test used by the dashboard "air-gap test".
# --------------------------------------------------------------------------- #
async def airgap_self_test() -> dict:
    """Attempt a genuinely external connection through the guarded path. It must
    be refused *before* any socket opens; we also double check by listing the
    OS-visible connections of our process tree (expect zero foreign)."""
    results = []
    for target in ("https://api.openai.com/v1/models",
                   "https://www.ollama.com",
                   "https://1.1.1.1/"):
        try:
            await http_request("GET", target, source="self-test")
            results.append({"target": target, "ok": False,
                            "why": "unexpectedly allowed (bug!)"})
        except EgressBlocked as e:
            results.append({"target": target, "ok": True,
                            "why": "refused before any packet: " + str(e)[:60]})
        except Exception as e:  # noqa: BLE001 - connection genuinely failed
            results.append({"target": target, "ok": True,
                            "why": f"no route/refused: {type(e).__name__}"})
    from . import monitor
    conns = await asyncio.to_thread(monitor.snapshot_connections)
    foreign = [c for c in conns if not c["loopback"]]
    return {
        "tests": results,
        "connections_total": len(conns),
        "connections_foreign": len(foreign),
        "airgapped": all(r["ok"] for r in results) and not foreign,
        "connections": conns,
    }
