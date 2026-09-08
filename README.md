# SEAL — Sovereign Enterprise AI Layer

A self-hosted, **air-gapped** agentic AI workbench prototype for industrial /
defence / government knowledge work. SEAL runs **entirely on one machine** — no
model, prompt, file or packet ever leaves the premises. It turns sensitive
routine work — inspection reports, approval notes, engineering data audits,
drawings and handwritten field notes — into real deliverables (Word / Excel /
code) using **open-weight models the site owns**.

Set in the fictional **Meridian PetroFab Ltd. (MPL), Kosiya (KS)** refinery, with
its own SOPs, templates and past correspondence in the local knowledge base.

> What you are claiming is proven here, not asserted: the dashboard shows a live
> **network monitor** fed by the operating system, and every model call / tool /
> retrieval is streamed to the UI.

---

## 1. The sovereign guarantee (how it is actually enforced)

Three cooperating mechanisms, each independently observable:

| Layer | Mechanism | Proof in the UI |
|---|---|---|
| 1. App | **Every** HTTP call the backend makes goes through one guarded path (`netguard.http_request`) that refuses any non-loopback host and logs it. Ollama is reached only on `127.0.0.1:11434`. | NetGuard event feed (blocked/local rows) |
| 2. Sandbox | Code the agent writes runs in a subprocess whose start-up (`sitecustomize.py`) **patches the socket layer** so any network attempt from generated code raises — fail-closed (the interpreter exits if the patch cannot be installed). Attempts are written to a JSONL log and streamed live. | Sandbox "NETWORK blocked" lines in the pipeline |
| 3. OS | The backend periodically lists the **actual TCP connections of the SEAL + Ollama process tree** (`lsof`). | Air-gap panel: every connection shown loopback, **foreign = 0** |

An **air-gap self-test** button attempts genuinely external targets
(`api.openai.com`, `ollama.com`, `1.1.1.1`) through the guarded path — each is
refused *before any packet*.

## 2. Model auto-selection (the router)

A small, transparent classifier routes each task to the owning local model and
publishes the decision, so the dashboard visibly shows the model **switching per
task**. Adding a model later = one line in `config.MODELS` + a router rule.

| Task type | Local model | Typical job |
|---|---|---|
| `code` | **qwen2.5-coder:3b** | write + verify Python in the sandbox |
| `files` | **qwen2.5-coder:3b** | create a real file/folder on the machine (Desktop, Documents, home) |
| `vision` / `document` / `chat` | **qwen2.5vl:3b** | OCR scans/drawings/handwriting, reasoning, drafting |
| embeddings | **nomic-embed-text** | local KB search |

Run on an Apple-Silicon M5 / 16 GB: all three models fit comfortably, swapped on
demand by Ollama (Metal-accelerated). Larger models (e.g. `qwen2.5-coder:7b`)
can be added later for stronger code generation.

## 3. The agent loop

A task arrives → the router picks a model → SEAL runs an iterative loop on that
model. The model *decides* what to do by emitting JSON tool calls; SEAL executes
them locally and feeds observations back until `finish`.

- 11 local tools: read/list files, `kb_search` / `get_sop`, `vision_read`
  (image/PDF → text), `run_code` (offline sandbox), `make_approval_note`
  (Word), `make_excel`, `finish`.
- **Desktop file creation**: asking SEAL to "create a file on my desktop"
  routes to a `files` task that uses the `create_file` tool to write a real
  file to the actual Desktop/Documents/home folder on the machine — not just
  the workspace.
- **Vision answers directly in chat**: a plain "review / describe this image"
  request (attached image/scan/PDF, no document deliverable asked for) is
  answered in one natural chat reply straight from the local vision
  transcription — it never enters the tool loop, so it can't stall on a
  "image transcribed" boilerplate.
- **Inline previews**: artifact chips open a preview drawer — Word/Excel/txt
  are shown as text, images as `<img>`, and PDFs render inline in the
  browser's native viewer, so nothing needs to be downloaded to be read.
- **Decide == draft**: a 3B model *decides* to make a deliverable, but heavy
  structured content is composed in a focused, separate drafting pass with the
  evidence gathered — so Word/Excel deliverables come out complete.
- **Automatic grounding**: document / vision / procedural questions first pull
  the governing SOPs from the local KB into context.
- **Guards**: JSON-only replies, step budget, repeat-call anti-loop, and
  safety nets that guarantee a document (or an authoritative audit report)
  always exists when the task asks for one.

## 4. End-to-end demos (all verified on this machine)

The dashboard's *Example tasks* run these five scenarios:

| # | Scenario | Model shown | Deliverable (verified) |
|---|---|---|---|
| A | **Scanned inspection report → Word approval note** (IR-V203-007 UT scan) | qwen2.5vl (vision) | `approval-note-…_APN-2026-0101.docx` — Cat-C, CML N7 = 5.4 mm below t_min 7.0 mm, basis SOP-101 |
| B | **Write & verify a GRN data-quality audit script** (two CSVs) | qwen2.5-coder (code) | `grn_quality_audit.xlsx` — 4 issues (BLANK_ITEM, BAD_QTY, UNKNOWN_PO) |
| C | **Read the P&ID** KS-SRU-P&ID-2210 | qwen2.5vl (vision) | Narrative: feed circuit + documented CUI location |
| D | **Procedural question** (seamless vs welded spools) | qwen2.5vl (chat) | Answer grounded in SOP-305 (RT + PWHT + MTC to heat no.) |
| E | **Handwritten field note** on V-203 | qwen2.5vl (vision) | Faithful transcription (wet insulation, rust, UT 5.4 mm, Cat-C) |

> **Honest note on scenario B.** A 3B coding model is not yet reliable enough for
> multi-condition audits: it oscillates between approaches, emits unterminated
> f-strings, and loops on pandas merge quirks. SEAL therefore treats audit
> *exactness* as non-negotiable: the coding model is still auto-selected and its
> draft attempts run in the sandbox (visible in the live log), but the
> authoritative report is produced by SEAL's **deterministic internal routine**
> and is labelled as such in the answer. This is representative of how a
> risk-averse industrial workbench should behave, and is the correct trade for a
> 3B model; larger models can take over authorship via the same path.

## 5. Quick start

```bash
# one-time: open-weight models are pulled locally by the launcher
brew install ollama        # if you don't have it

./scripts/run.sh           # starts ollama (if needed), ensures models, serves on :8000
# open http://127.0.0.1:8000
```

The launcher binds to `127.0.0.1` only. Models are downloaded once during setup
(that download is the only network activity SEAL ever causes); afterwards no
external traffic occurs — the dashboard's network monitor proves it live.

Run one-off API calls:

```bash
curl -s -X POST http://127.0.0.1:8000/api/run -H 'Content-Type: application/json' -d '{
  "task": "…task…",
  "files": ["inputs/demo_a/IR-V203-007_scan.pdf"]
}'
curl -s http://127.0.0.1:8000/api/run/<sid>          # poll result + artifacts
curl -s http://127.0.0.1:8000/api/net/snapshot       # OS connection snapshot
curl -s http://127.0.0.1:8000/api/artifact/preview?path=outputs/<sid>/<file>
```

## 6. Repository layout

```
backend/
  config.py        paths + MODELS registry            router.py      task→model
  events.py        async event bus (SSE)              kb.py          local KB + embeddings
  models.py        guarded Ollama client               netguard.py    3-layer egress guard
  sandbox.py       offline code subprocess            tools.py       local tool registry
  docgen.py        Word/Excel renderers                media.py       image/PDF → base64
  orchestrator.py  the agent loop + compose passes     api.py         FastAPI + SSE
knowledge/         MPL SOPs, templates, past approvals, correspondence, P&ID doc
dashboard/static/  the control-room UI (HTML/CSS/JS)
scripts/           seed_media.py, run.sh
media/seed/        generated IR scan, P&ID, field note
workspace/inputs/  demo data (PDF scan, CSVs)
```

## 7. Current limitations & upgrade path

- **3B models** keep this on a 16 GB laptop but cap reasoning, formatting
  robustness and code convergence (see note above). The router, tools and
  compose architecture are model-agnostic — swap in larger open-weight models
  via `config.MODELS` with no redesign.
- Code sandbox is process-level isolation on the host (no Docker), sufficient
  for the prototype; an industrial build would add container/OS sandboxing.
- Vision accuracy depends on the scan quality and the model; larger VL models
  improve small-text OCR materially.
