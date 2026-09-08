"""Tool registry executed by the SEAL agent. Every tool is local: file ops stay
under the workspace, code runs in the sandbox, docs are generated with
python-docx/openpyxl, media is read by the on-prem vision model, and knowledge
comes from the local KB connector."""
from __future__ import annotations

import json
import os

from . import config, docgen, events, kb, media, models, sandbox

_ALLOWED_TOOL_ARGS = {
    "make_approval_note": set(docgen.APPROVAL_FIELDS),
}


def _resolve(rel: str, allowed_roots: tuple[str, ...] = (config.WORKSPACE,)) -> str | None:
    """Resolve a path the model gave, forcing it to stay under allowed roots."""
    if not rel or rel.startswith("/"):
        return None
    cands = [os.path.join(root, rel) for root in allowed_roots]
    # allow exact workspace-relative as-is
    cands.insert(0, os.path.join(config.WORKSPACE, rel))
    for c in cands:
        real = os.path.realpath(c)
        for root in allowed_roots:
            if real.startswith(os.path.realpath(root)) and os.path.exists(real):
                return real
    return None


def _data_profile(path: str) -> tuple[str, list[str]] | None:
    """Header + first sample rows of a CSV/text data file, so a coding model can
    write against the real schema instead of guessing column names."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".csv", ".txt", ".tsv"):
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = [ln.rstrip("\n") for ln in fh.readlines()[:5] if ln.strip()]
        if not lines:
            return None
        return lines[0], lines[1:4]
    except OSError:
        return None


class ToolKit:
    def __init__(self, session_id: str, session_dir: str, input_files: list[str] | None = None):
        self.sid = session_id
        self.session_dir = session_dir
        self.out_dir = os.path.join(config.OUTPUTS, session_id)
        self.work_dir = os.path.join(session_dir, "sandbox")
        self.sbx = sandbox.Sandbox(self.work_dir)
        os.makedirs(self.out_dir, exist_ok=True)
        self.events: list[dict] = []
        # copy the task's attached data files into the sandbox cwd so generated
        # code can read them by bare filename (the model never knows absolute paths)
        self.inputs_in_sandbox: list[str] = []
        self.data_profiles: list[str] = []
        for f in (input_files or []):
            p = _resolve(f, (config.WORKSPACE, config.ROOT))
            if not p or not os.path.isfile(p):
                continue
            base = os.path.basename(p)
            try:
                import shutil
                shutil.copy(p, os.path.join(self.work_dir, base))
                self.inputs_in_sandbox.append(base)
                prof = _data_profile(p)
                if prof:
                    self.data_profiles.append(f"[{base}] columns: {prof[0]}\n  sample rows:\n  " +
                                              "\n  ".join(prof[1]))
            except OSError:
                pass

    # ---- helpers --------------------------------------------------------
    def _event(self, evt: str, **kw):
        rec = {"evt": evt, "sid": self.sid, **kw}
        self.events.append(rec)
        events.publish(evt, sid=self.sid, **kw)

    def spec(self) -> list[dict]:
        """JSON schema served to the model in the system prompt."""
        return [
            {"name": "list_workspace",
             "desc": "List files available under the on-prem workspace.",
             "args": {"root": "subfolder like 'inputs/demo_a' (optional)"}},
            {"name": "read_file",
             "desc": "Read a text file (md/csv/txt/py/log) from the workspace.",
             "args": {"path": "workspace-relative path"}},
            {"name": "kb_search",
             "desc": "Search the company knowledge base (SOPs, manuals, past approvals) and return top passages.",
             "args": {"query": "search phrase", "k": "how many passages (optional, default 5)"}},
            {"name": "get_sop",
             "desc": "Fetch the full text of a knowledge document by name, e.g. 'sop/SOP-101_Pressure_Vessel_Inspection.md'.",
             "args": {"doc": "knowledge-relative path"}},
            {"name": "vision_read",
             "desc": "OCR / read an image or scanned PDF (e.g. inspection report, drawing, handwriting).",
             "args": {"paths": ["workspace-relative image/pdf paths"]}},
            {"name": "run_code",
             "desc": "Execute Python in the offline sandbox (Python ONLY, not C++/other languages); network is blocked; returns stdout/stderr and files created. The task's attached data files are already in the sandbox folder — read them by bare filename. Available libs: numpy, pandas, openpyxl + stdlib. Great for verifying Python calculations or data scripts.",
             "args": {"code": "full python source", "timeout": "seconds (optional)"}},
            {"name": "write_file",
             "desc": "Create and save any source code file (e.g. .cpp, .c, .py, .sh, .txt, .json, .html) directly to workspace deliverables. Use this whenever asked to make or write a code file.",
             "args": {"path": "filename like 'main.cpp'", "content": "file contents"}},
            {"name": "create_file",
             "desc": "Create a file on the user's real machine at a real location (Desktop, Documents, home folder, etc.). The path may be absolute or start with ~ (e.g. '~/Desktop/note.txt' or '/Users/sanchitapathak/Desktop/note.txt'). Use this when the user asks to put a file on their Desktop or in a folder outside the workspace.",
             "args": {"path": "absolute or ~-prefixed destination path", "content": "file contents"}},
            {"name": "make_approval_note",
             "desc": "Generate a Word (.docx) approval note in the MPL format (SOP-202).",
             "args": {"fields": {"title": "", "apn_no": "", "date": "", "plant": "",
                                 "site": "Kosiya (KS)", "asset": "", "discipline": "",
                                 "originator": "", "classification": "Cat-B",
                                 "background": "", "findings": [{"item": "", "detail": "", "evidence": ""}],
                                 "risk_safety": "", "risk_production": "", "risk_cost": "",
                                 "consequence": "", "action_scope": "", "action_duration": "",
                                 "cost_inr": "", "basis": "", "prepared_by": "", "checked_by": ""}}},
            {"name": "make_excel",
             "desc": "Generate a styled .xlsx report.",
             "args": {"filename": "name.xlsx", "title": "", "headers": ["col"], "rows": [["val"]], "note": ""}},
            {"name": "finish",
             "desc": "Submit the final answer (and any created artifact paths) to the user.",
             "args": {"answer": "final response text", "artifacts": ["relative path(s) to deliverables under outputs/"]}},
        ]

    # ---- file tools -----------------------------------------------------
    def list_workspace(self, root: str = "") -> dict:
        base = os.path.join(config.WORKSPACE, root)
        real = os.path.realpath(base)
        if not real.startswith(os.path.realpath(config.WORKSPACE)) or not os.path.isdir(real):
            return {"ok": False, "text": f"no such workspace folder '{root}'"}
        rows = []
        for r, _d, files in os.walk(real):
            for f in sorted(files):
                full = os.path.join(r, f)
                rel = os.path.relpath(full, config.WORKSPACE)
                rows.append(f"{rel}  ({os.path.getsize(full)}B)")
        return {"ok": True, "text": ("\n".join(rows) or "(empty)")[:3000]}

    def read_file(self, path: str) -> dict:
        p = _resolve(path, (config.WORKSPACE, config.KNOWLEDGE))
        if not p:
            return {"ok": False, "text": f"cannot read '{path}' (must be inside the workspace)"}
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                return {"ok": True, "text": fh.read()[:6000]}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "text": f"read failed: {e}"}

    # ---- knowledge tools -------------------------------------------------
    async def kb_search(self, query: str, k: int = 5) -> dict:
        hits = await kb.search(query, k=int(k))
        if not hits:
            return {"ok": True, "text": "(no knowledge base hits)"}
        lines = []
        for h in hits:
            lines.append(f"[score {h['score']}] {h['doc']}:\n{h['text']}")
        return {"ok": True, "text": "\n\n".join(lines)[:3500]}

    def get_sop(self, doc: str) -> dict:
        txt = kb.read_doc(doc)
        if not txt:
            return {"ok": False, "text": f"unknown knowledge doc '{doc}'. use list from kb_search."}
        return {"ok": True, "text": txt[:6000]}

    # ---- multimodal -------------------------------------------------------
    async def vision_read(self, paths: list) -> dict:
        resolved = [p for p in (_resolve(x, (config.WORKSPACE, config.ROOT)) for x in paths) if p]
        if not resolved:
            return {"ok": False, "text": f"could not resolve any image/pdf from {paths}"}
        parts = []
        for p in resolved:
            imgs = media.images_of(p)
            if not imgs:
                continue
            prompt = ("You are SEAL OCR for Meridian PetroFab. Transcribe this scanned/inspection "
                      "or drawing content exhaustively and faithfully. Output the visible document "
                      "structure, headings, table cell values, numbers, units and remarks. Do not "
                      "add facts that are not visible.")
            msgs = [{"role": "user", "content": prompt}]
            txt, _ = await models.chat("vision", msgs, task="multimodal", phase="vision-read",
                                       images=[im["b64"] for im in imgs])
            parts.append(f"--- FILE: {os.path.relpath(p, config.WORKSPACE)} ---\n{txt}")
        return {"ok": True, "text": "\n\n".join(parts)[:6000]}

    # ---- code ------------------------------------------------------------
    async def run_code(self, code: str, timeout: int = 90) -> dict:
        res = await self.sbx.run(code, timeout=int(timeout))
        for e in res.get("egress_attempts", []):
            events.publish("netguard.event", kind="blocked",
                           target=e.get("target", "sandbox network attempt"),
                           source="sandbox", allowed=False)
        txt = []
        txt.append(f"[exit {res['code']}] in {res['seconds']}s")
        if self.inputs_in_sandbox:
            txt.append("INPUT FILES in this sandbox folder (read by bare name): "
                       + ", ".join(self.inputs_in_sandbox))
        if res["stdout"]:
            txt.append("STDOUT:\n" + res["stdout"])
        if res["stderr"]:
            txt.append("STDERR:\n" + res["stderr"])
        if res["egress_attempts"]:
            txt.append("NETWORK: sandbox blocked " +
                       str(len(res["egress_attempts"])) + " outbound attempt(s).")
        if res["created_files"]:
            txt.append("FILES CREATED in sandbox: " + ", ".join(res["created_files"]))
            self._copy_created(res["created_files"])
        return {"ok": res["code"] == 0, "text": "\n\n".join(txt)[:4000]}

    def _copy_created(self, created: list[str]):
        for rel in created:
            src = os.path.join(self.work_dir, rel)
            if not os.path.isfile(src):
                continue
            if rel.endswith((".xlsx", ".xls", ".csv", ".docx", ".png", ".pdf", ".json", ".txt",
                             ".cpp", ".c", ".h", ".hpp", ".py", ".sh", ".sql", ".html",
                             ".css", ".js", ".ts", ".md", ".yaml", ".yml")):
                dst = os.path.join(self.out_dir, os.path.basename(rel))
                try:
                    import shutil
                    shutil.copy(src, dst)
                    events.publish("artifact.created", sid=self.sid,
                                   path=os.path.relpath(dst, config.WORKSPACE),
                                   kind="data")
                except Exception:  # noqa: BLE001
                    pass

    # ---- deliverables ----------------------------------------------------
    def create_file(self, path: str, content: str) -> dict:
        """Write a file to a real user-visible location on this machine (Desktop,
        Documents, home folder, etc.). The model gives an absolute or ~-prefixed
        path and the tool resolves it against the actual user's home directory.
        Unlike write_file this is deliberately NOT confined to the workspace."""
        if not path or not path.strip():
            return {"ok": False,
                    "text": "create_file needs a path like '~/Desktop/note.txt' or "
                            "an absolute path such as /Users/sanchitapathak/Desktop/note.txt."}
        p = os.path.expanduser(path.strip())
        if not os.path.isabs(p):
            p = os.path.join(os.path.expanduser("~"), p)
        try:
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(content or "")
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "text": f"create_file failed: {e}"}
        events.publish("artifact.created", sid=self.sid, path=p, kind="file",
                       title=os.path.basename(p), name=os.path.basename(p))
        return {"ok": True,
                "text": f"Created file at {p} ({len(content or '')} chars). "
                        "Tell the user the exact path and what you put in it."}

    def write_file(self, path: str, content: str) -> dict:
        if not path or not path.strip():
            return {"ok": False, "text": "write_file needs a valid filename like 'main.cpp'"}
        base = os.path.basename(path.strip())
        out = os.path.join(self.out_dir, base)
        try:
            with open(out, "w", encoding="utf-8") as fh:
                fh.write(content or "")
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "text": f"write_file failed: {e}"}
        rel = os.path.relpath(out, config.WORKSPACE)
        events.publish("artifact.created", sid=self.sid, path=rel, kind="code",
                       name=base, title=base)
        return {"ok": True, "text": f"Saved deliverable file to workspace/{rel} ({len(content or '')} chars). Tell the user the path."}

    def make_approval_note(self, fields: dict) -> dict:
        fields = fields or {}
        fields = {k: v for k, v in fields.items() if k in docgen.APPROVAL_FIELDS}
        fields.setdefault("site", "Kosiya (KS)")
        fields.setdefault("classification", "Cat-B")
        if not fields.get("title"):
            fields["title"] = "Engineering Action"
        apn = str(fields.get("apn_no") or "")
        if "XXX" in apn or not apn:
            fields["apn_no"] = apn = _next_apn()
        fname = re_slug(fields.get("title")) + "_" + apn.replace("/", "-") + ".docx"
        out = os.path.join(self.out_dir, fname)
        try:
            docgen.build_approval_note(fields, out)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "text": f"docx generation failed: {e}"}
        rel = os.path.relpath(out, config.WORKSPACE)
        events.publish("artifact.created", sid=self.sid, path=rel, kind="docx",
                       title=fields.get("title"))
        return {"ok": True, "text": f"Created Word approval note at workspace/{rel}. "
                                    "Tell the user the exact path and a 2-line summary."}

    def make_excel(self, filename: str, title: str, headers: list, rows: list, note: str = "") -> dict:
        headers = [str(h) for h in (headers or [])]
        data = [[("" if v is None else v) for v in r] for r in (rows or [])]
        # refuse to write an empty shell: the report must carry real columns and rows
        if not filename.strip() or not headers or not data:
            return {"ok": False,
                    "text": "make_excel needs non-empty args: filename like 'report.xlsx', "
                            "headers = [column names...], rows = [[cell values per row]...]. "
                            "Build the rows from the actual data; nothing was written yet."}
        out = os.path.join(self.out_dir, (filename or "report.xlsx"))
        try:
            docgen.build_xlsx(out, title or filename, headers, data, note or "")
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "text": f"xlsx generation failed: {e}"}
        rel = os.path.relpath(out, config.WORKSPACE)
        events.publish("artifact.created", sid=self.sid, path=rel, kind="xlsx", title=title)
        return {"ok": True, "text": f"Created Excel workbook at workspace/{rel}."}

    # ---- dispatch --------------------------------------------------------
    async def dispatch(self, name: str, args: dict) -> tuple[bool, str]:
        args = args or {}
        handler = getattr(self, name, None)
        if handler is None:
            return False, (f"Unknown tool '{name}'. Available: "
                           + ", ".join(t["name"] for t in self.spec()) + ". finish.")
        self._event("tool.started", name=name)
        try:
            if name == "make_approval_note":
                res = self.make_approval_note(args.get("fields"))
            elif name == "list_workspace":
                res = self.list_workspace(args.get("root", ""))
            elif name == "read_file":
                res = self.read_file(args.get("path", ""))
            elif name == "write_file":
                res = self.write_file(args.get("path", ""), args.get("content", ""))
            elif name == "create_file":
                res = self.create_file(args.get("path", ""), args.get("content", ""))
            elif name == "kb_search":
                res = await self.kb_search(args.get("query", ""), args.get("k", 5))
            elif name == "get_sop":
                res = self.get_sop(args.get("doc", ""))
            elif name == "vision_read":
                res = await self.vision_read(args.get("paths") or [])
            elif name == "run_code":
                res = await self.run_code(args.get("code", ""), args.get("timeout", 90))
            elif name == "make_excel":
                res = self.make_excel(args.get("filename", ""), args.get("title", ""),
                                      args.get("headers", []), args.get("rows", []),
                                      args.get("note", ""))
            else:
                res = {"ok": False, "text": f"no handler for {name}"}
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "text": f"tool {name} raised: {e}"}
        ok = bool(res.get("ok", True))
        self._event("tool.done", name=name, ok=ok,
                    summary=(res.get("text") or "")[:160])
        return ok, res.get("text", "")


def re_slug(s: str) -> str:
    import re
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s[:60] or "note"


_APN_COUNTER = os.path.join(config.WORKSPACE, ".apn_counter")


def _next_apn() -> str:
    """Sequential MPL approval-note number, persisted so runs don't collide."""
    n = 100
    try:
        with open(_APN_COUNTER) as fh:
            n = int(fh.read().strip() or "100")
    except (OSError, ValueError):
        n = 100
    n += 1
    try:
        with open(_APN_COUNTER, "w") as fh:
            fh.write(str(n))
    except OSError:
        pass
    return f"APN-2026-{n:04d}"
