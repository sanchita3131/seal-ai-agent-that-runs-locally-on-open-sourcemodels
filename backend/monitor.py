"""OS-level network visibility for the air-gap proof.

Lists the live TCP endpoints of the SEAL process tree (backend + any sandboxed
code children) plus the local Ollama server, then classifies each as loopback or
foreign. The dashboard renders this as the live 'network monitor'.
"""
from __future__ import annotations

import ipaddress
import os
import re
import subprocess


def _run(args: list[str]) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True,
                              timeout=6).stdout
    except Exception:
        return ""


def _own_tree_pids() -> list[int]:
    pids = {os.getpid()}
    out = _run(["ps", "-axo", "pid=,ppid="])
    ppid_map: dict[int, int] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            try:
                ppid_map[int(parts[0])] = int(parts[1])
            except ValueError:
                pass
    changed = True
    while changed:  # walk all descendants of the backend
        changed = False
        for pid, ppid in list(ppid_map.items()):
            if ppid in pids and pid not in pids:
                pids.add(pid)
                changed = True
    return sorted(pids)


def _target_pids() -> list[int]:
    pids = set(_own_tree_pids())
    # The local Ollama server is identified as whoever LISTENs on 127.0.0.1:11434
    # (i.e. precisely the process SEAL talks to), not any desktop helper.
    out = _run(["lsof", "-nP", "-iTCP:11434", "-sTCP:LISTEN", "-t"])
    for tok in out.split():
        try:
            pids.add(int(tok))
        except ValueError:
            pass
    return sorted(pids)


def _is_loopback_host(host: str) -> bool:
    host = host.lower()
    if host in ("localhost", "127.0.0.1", "::1", "localhost.localdomain"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def snapshot_connections() -> list[dict]:
    pids = _target_pids()
    if not pids:
        return []
    out = _run(["lsof", "-nP", "-a", "-iTCP",
                "-p", ",".join(str(p) for p in pids)])
    rows: list[dict] = []
    for line in out.splitlines():
        toks = line.split()
        if len(toks) < 9 or toks[7] not in ("TCP", "UDP"):
            continue
        cmd, pid, name = toks[0], toks[1], toks[8]
        state = ""
        if "(ESTABLISHED)" in name:
            state = "ESTABLISHED"
        elif "(LISTEN)" in name:
            state = "LISTEN"
        m = re.search(r"([^ ]+)->([^ ]+)", name)
        if not m:
            continue  # pure listener on this row
        local, remote = m.group(1), m.group(2)
        remote_host = remote.split(":")[0]
        loopback = _is_loopback_host(remote_host)
        rows.append({"pid": int(pid), "cmd": cmd, "local": local, "remote": remote,
                     "state": state, "loopback": loopback})
    return rows


def foreign_count() -> int:
    return sum(1 for c in snapshot_connections() if not c["loopback"])
