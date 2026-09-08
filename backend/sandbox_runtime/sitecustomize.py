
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
