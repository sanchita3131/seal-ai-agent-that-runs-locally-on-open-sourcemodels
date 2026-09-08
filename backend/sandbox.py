"""Code sandbox. Generated code runs as a subprocess pinned to a per-run working
directory, with the NetGuard sitecustomize loaded first so *any* socket-level
network attempt from the code raises and is recorded. No Docker required; the
isolation the prototype claims is: local process, no network, short timeout,
restricted cwd. stdout/stderr are captured and returned to the agent."""
from __future__ import annotations

import os
import subprocess
import sys
import time

from . import config, netguard

BLOCKLOG = config.SANDBOX_BLOCKLOG


class Sandbox:
    def __init__(self, workdir: str):
        self.workdir = workdir
        os.makedirs(workdir, exist_ok=True)
        netguard.ensure_sandbox_runtime()

    def _read_egress_delta(self, offset: int) -> tuple[list[dict], int]:
        lines = []
        try:
            with open(BLOCKLOG) as fh:
                fh.seek(offset)
                for ln in fh:
                    ln = ln.strip()
                    if ln:
                        try:
                            lines.append(__import__("json").loads(ln))
                        except Exception:  # noqa: BLE001
                            pass
        except FileNotFoundError:
            return [], offset
        return lines, os.path.getsize(BLOCKLOG)

    def _files(self) -> list[str]:
        out = []
        for root, _d, files in os.walk(self.workdir):
            for fn in files:
                if fn in ("main.py",):
                    continue
                rel = os.path.relpath(os.path.join(root, fn), self.workdir)
                out.append(rel)
        return sorted(out)

    async def run(self, code: str, timeout: int = 90) -> dict:
        events = []
        offset = os.path.getsize(BLOCKLOG) if os.path.exists(BLOCKLOG) else 0
        t0 = time.time()
        main_py = os.path.join(self.workdir, "main.py")
        with open(main_py, "w") as fh:
            fh.write(code)
        before = set(self._files())  # pre-copied inputs count as baseline, not as output
        env = dict(os.environ)
        env["SEAL_SANDBOX"] = "1"
        env["SEAL_BLOCKLOG"] = BLOCKLOG
        env["PYTHONPATH"] = config.RUNTIME_DIR + os.pathsep + env.get("PYTHONPATH", "")
        try:
            proc = subprocess.run(
                [sys.executable, main_py],
                cwd=self.workdir, env=env, capture_output=True, text=True,
                timeout=timeout)
            rc, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired:
            rc, out, err = 124, "", f"timed out after {timeout}s"
        delta, _ = self._read_egress_delta(offset)
        for e in delta:  # surface to the event bus immediately
            events.append(e)
        created = [f for f in self._files() if f not in before]
        return {"code": rc, "stdout": out[-4000:], "stderr": err[-2000:],
                "seconds": round(time.time() - t0, 2),
                "egress_attempts": delta,
                "created_files": created}
