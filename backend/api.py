"""FastAPI application. Serves the local dashboard + JSON/SSE API. The event bus
feeds a single SSE stream so the UI can render the live agent timeline, model
switching, KB retrievals and the network monitor together."""
from __future__ import annotations

import asyncio
import json
import os

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import config, docgen, events, kb, models, monitor, netguard, orchestrator

_runs: dict[str, dict] = {}
_current: asyncio.Task | None = None
_current_sid: str | None = None


async def _background_run(sid: str, task: str, files: list[str], history: list[dict] | None = None):
    try:
        result = await orchestrator.run_agent(task, files, sid=sid, history=history)
        result["status"] = result.get("status") or "ok"
        _runs[sid] = result
    except Exception as e:  # noqa: BLE001
        _runs[sid] = {"status": "error", "error": str(e)[:500], "session_id": sid}
        events.publish("run.error", sid=sid, error=str(e)[:300])
    finally:
        global _current, _current_sid
        _current = None
        _current_sid = None


def _event_replay(n: int = 80) -> list[str]:
    return [json.dumps(r) for r in events.history()[-n:]]


def create_app() -> FastAPI:
    app = FastAPI(title="SEAL — Sovereign Enterprise AI Layer")
    app.add_middleware(CORSMiddleware, allow_origins=["*"],
                       allow_methods=["*"], allow_headers=["*"])

    @app.on_event("startup")
    async def _startup():
        netguard.ensure_sandbox_runtime()
        asyncio.get_event_loop().create_task(_warm_kb())

    async def _warm_kb():
        await asyncio.sleep(1.5)
        try:
            await kb.ensure_built()
        except Exception as e:  # noqa: BLE001
            events.publish("kb.error", error=str(e)[:300])

    @app.get("/api/health")
    async def health():
        return {"ok": True, "name": "SEAL", "site": "Meridian PetroFab Ltd. — Kosiya (KS)",
                "air_gapped": True}

    @app.get("/api/status")
    async def status():
        tags = await models.local_tags()
        loaded = await models.local_ps()
        return {
            "running": _current_sid,
            "busy": _current is not None and not _current.done(),
            "models_available": [t["name"] for t in tags],
            "loaded": [{"name": m["name"], "size_vram": m.get("size_vram"),
                        "until": m.get("expires_at")} for m in loaded],
            "kb": kb.store_state(),
            "monitor": {"configured_models": list(config.MODELS)},
        }

    # ---------------- agent runs -----------------------------------------
    @app.post("/api/run")
    async def start_run(body: dict):
        task = (body.get("task") or "").strip()
        files = [f for f in (body.get("files") or []) if isinstance(f, str)]
        raw_hist = body.get("history") or []
        history = [{"role": str(h.get("role")), "text": str(h.get("text"))[:600]}
                   for h in raw_hist if isinstance(h, dict) and h.get("role") in ("user", "assistant")]
        history = history[-8:]
        if not task:
            raise HTTPException(400, "task text required")
        global _current, _current_sid
        if _current is not None and not _current.done():
            raise HTTPException(409, "SEAL is already running a task")
        sid = "run-" + __import__("uuid").uuid4().hex[:8]
        _current = asyncio.get_event_loop().create_task(_background_run(sid, task, files, history))
        _current_sid = sid
        events.publish("run.queued", sid=sid, task=task[:200])
        return {"sid": sid, "queued": True}

    @app.get("/api/run/{sid}")
    async def run_result(sid: str):
        if sid in _runs:
            return _runs[sid]
        return {"status": "running" if _current_sid == sid else "unknown"}

    @app.post("/api/cancel")
    async def cancel():
        global _current, _current_sid
        if _current and not _current.done():
            _current.cancel()
            events.publish("run.cancelled", sid=_current_sid)
        return {"cancelled": True}

    # ---------------- streaming event bus ---------------------------------
    @app.get("/api/stream")
    async def stream():
        async def gen():
            q = events.subscribe()
            try:
                for line in _event_replay(90):
                    yield f"data: {line}\n\n"
                while True:
                    try:
                        item = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {item}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                events.unsubscribe(q)
        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    @app.get("/api/events/history")
    async def history(evt: str = ""):
        items = events.history()
        if evt:
            items = [e for e in items if e["evt"] == evt]
        return items[-200:]

    # ---------------- artifacts -------------------------------------------
    @app.get("/api/artifacts")
    async def artifacts():
        rows = []
        for root, _d, files in os.walk(config.OUTPUTS):
            for fn in files:
                p = os.path.join(root, fn)
                rel = os.path.relpath(p, config.WORKSPACE)
                rows.append({"path": rel, "name": fn, "size": os.path.getsize(p),
                             "ext": os.path.splitext(fn)[1].lstrip(".")})
        return sorted(rows, key=lambda r: r["path"])

    @app.get("/api/artifact/file")
    async def artifact_file(path: str):
        full = os.path.realpath(os.path.join(config.WORKSPACE, path))
        if not full.startswith(os.path.realpath(config.WORKSPACE)) or not os.path.isfile(full):
            raise HTTPException(404, "artifact not found")
        mime = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                "pdf": "application/pdf", "csv": "text/csv", "txt": "text/plain",
                "json": "application/json"}.get(os.path.splitext(path)[1].lstrip(".").lower(),
                                                "application/octet-stream")
        return FileResponse(full, media_type=mime)

    @app.get("/api/artifact/preview")
    async def artifact_preview(path: str):
        full = os.path.realpath(os.path.join(config.WORKSPACE, path))
        if not full.startswith(os.path.realpath(config.WORKSPACE)) or not os.path.isfile(full):
            raise HTTPException(404, "artifact not found")
        ext = os.path.splitext(path)[1].lstrip(".").lower()
        if ext in ("png", "jpg", "jpeg", "webp"):
            return {"kind": "image", "text": ""}
        if ext == "pdf":
            return {"kind": "pdf", "text": ""}
        return {"kind": "text", "text": docgen.preview(full)}

    @app.post("/api/upload")
    async def upload(file: UploadFile = File(...)):
        safe = os.path.basename(file.filename or "upload.bin")
        dest = os.path.join(config.UPLOADS, safe)
        n = 1
        while os.path.exists(dest):
            root, ext = os.path.splitext(safe)
            dest = os.path.join(config.UPLOADS, f"{root}-{n}{ext}")
            n += 1
        with open(dest, "wb") as fh:
            fh.write(await file.read())
        return {"path": os.path.relpath(dest, config.WORKSPACE), "size": os.path.getsize(dest)}

    # ---------------- knowledge base --------------------------------------
    _KB_ADDABLE = (".md", ".txt", ".csv")  # plain text the chunker can index

    @app.post("/api/kb/add")
    async def kb_add(files: list[UploadFile] = File(...)):
        """Add knowledge files from the UI. Saved under knowledge/uploads/ and the
        local index is rebuilt with the on-prem embedding model."""
        added: list[str] = []
        for f in files:
            name = os.path.basename(f.filename or "").strip()
            if not name or os.path.splitext(name)[1].lower() not in _KB_ADDABLE:
                continue
            dest_dir = os.path.join(config.KNOWLEDGE, "uploads")
            os.makedirs(dest_dir, exist_ok=True)
            base = name
            root, ext = os.path.splitext(base)
            dest = os.path.join(dest_dir, base)
            n = 1
            while os.path.exists(dest):
                dest = os.path.join(dest_dir, f"{root}-{n}{ext}")
                n += 1
            data = await f.read()
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("utf-8", errors="replace")
            with open(dest, "w", encoding="utf-8") as fh:
                fh.write(text)
            added.append(os.path.relpath(dest, config.KNOWLEDGE))
        if added:
            await kb.rebuild()
        state = kb.store_state()
        return {"added": added, "docs": state["docs"], "chunks": state["chunks"]}

    @app.post("/api/kb/rebuild")
    async def rebuild():
        await kb.rebuild()
        return {"chunks": kb.store_state()["chunks"]}

    @app.get("/api/kb/search")
    async def kb_search(q: str, k: int = 4):
        hits = await kb.search(q, k=k)
        return {"hits": hits, "docs": kb.list_docs()}

    @app.get("/api/kb/doc")
    async def kb_doc(name: str = ""):
        txt = kb.read_doc(name)
        if txt is None:
            raise HTTPException(404, "no such knowledge document")
        return {"name": name, "text": txt[:14000]}

    @app.get("/api/kb/docs")
    async def kb_docs():
        await kb.ensure_built()
        state = kb.store_state()
        return {"docs": state["docs"], "chunks": state["chunks"], "built": state["built"]}

    # ---------------- examples ---------------------------------------------
    @app.get("/api/examples")
    async def examples():
        return {
            "examples": [
                {"id": "apn", "title": "Scanned inspection → Approval Note (Word)",
                 "task": ("Inspection report IR-V203-007 has been scanned (external inspection of "
                          "pressure vessel V-203 in the Secondary Reformer Unit). Read the report, "
                          "extract the key findings, consult the governing SOP in the knowledge base, "
                          "and draft a complete Word approval note recommending the required action."),
                 "files": ["inputs/demo_a/IR-V203-007_scan.pdf"]},
                {"id": "code", "title": "Write & verify a GRN data-quality audit script",
                 "task": ("Write a Python script that runs a data-quality audit of the attached "
                          "goods-received CSV. For every row output one issue row per check that "
                          "fails, where issue is always ONE of these exact codes: BLANK_ITEM (empty "
                          "item text), BAD_QTY (quantity is not a number, or below 1), DUP_KEY "
                          "(same po_no + po_line as an earlier row), UNKNOWN_PO (the po_no does not "
                          "occur anywhere in purchase_ledger.csv). Save 'grn_quality_audit.xlsx' "
                          "with columns: po_no, po_line, issue. Build the workbook row by row with "
                          "openpyxl (append [po_no, po_line, code]). No formatted text is needed — "
                          "print the collected rows list to stdout to verify."),
                 "files": ["inputs/demo_b/purchase_ledger.csv", "inputs/demo_b/received_goods.csv"]},
                {"id": "pid", "title": "Read the P&ID",
                 "task": ("Here is P&ID KS-SRU-P&ID-2210 for the V-203 feed preheat area. Describe the "
                          "feed gas circuit from the inlet line through V-203, and point out where the "
                          "documented CUI risk sits."),
                 "files": ["media/seed/KS-SRU-P&ID-2210.png"]},
                {"id": "kbq", "title": "Ask a procedure question",
                 "task": ("Per company procedures, when may a vendor's welded spool construction be "
                          "accepted where MPL specified seamless? Cite the relevant SOP."),
                 "files": []},
                {"id": "hand", "title": "Handwritten field note",
                 "task": ("A field engineer left this handwritten note about V-203. Read it and draft a "
                          "one-paragraph briefing email for the process safety engineer."),
                 "files": ["media/seed/field_note_V203.png"]},
            ]
        }

    # ---------------- air-gap / network ------------------------------------
    @app.post("/api/net/test")
    async def net_test():
        res = await netguard.airgap_self_test()
        events.publish("airgap.test", **{k: v for k, v in res.items() if k != "connections"})
        return res

    @app.get("/api/net/snapshot")
    async def net_snapshot():
        conns = await asyncio.to_thread(monitor.snapshot_connections)
        foreign = [c for c in conns if not c["loopback"]]
        return {"connections": conns, "foreign": len(foreign), "total": len(conns)}

    @app.get("/api/net/events")
    async def net_events():
        items = [e for e in events.history() if e["evt"] == "netguard.event"]
        return items[-100:]

    # ---------------- static dashboard ------------------------------------
    app.mount("/", StaticFiles(directory=config.STATIC, html=True), name="static")
    return app


app = create_app()
