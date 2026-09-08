"""Local Knowledge Base connector. MPL manuals / SOPs / past correspondence are
chunked, embedded with the *local* nomic-embed-text model and searched with a
cosine scan — no external store, no external embedding API. Search hits are
published as kb.retrieved events so the dashboard can show grounding sources."""
from __future__ import annotations

import json
import os
import re

import numpy as np

from . import config, events, models

_CACHE = os.path.join(config.WORKSPACE, "kb_index.npz")
_chunks: list[dict] = []
_matrix: np.ndarray | None = None
_built = False


def _walk_knowledge() -> list[str]:
    # .md plus plain-text docs added through the UI (.txt/.csv are chunked as text)
    paths = []
    for root, _dirs, files in os.walk(config.KNOWLEDGE):
        for fn in sorted(files):
            if fn.endswith((".md", ".txt", ".csv")):
                paths.append(os.path.join(root, fn))
    return paths


def _split_chunks(text: str, src: str, limit: int = 1100) -> list[str]:
    text = re.sub(r"\r\n?", "\n", text)
    blocks = re.split(r"\n\s*\n", text)
    out = []
    for blk in blocks:
        blk = blk.strip()
        if not blk:
            continue
        if len(blk) <= limit:
            out.append(blk)
            continue
        # split long blocks on sentence-ish boundaries
        cur = ""
        for sent in re.split(r"(?<=[.!?])\s+|\n", blk):
            if len(cur) + len(sent) < limit:
                cur = (cur + " " + sent).strip()
            else:
                if cur:
                    out.append(cur)
                cur = sent
        if cur:
            out.append(cur)
    return out


async def _rebuild():
    global _matrix, _chunks, _built
    paths = _walk_knowledge()
    chunk_meta: list[dict] = []
    texts: list[str] = []
    for p in paths:
        rel = os.path.relpath(p, config.KNOWLEDGE)
        with open(p, encoding="utf-8") as fh:
            raw = fh.read()
        for i, c in enumerate(_split_chunks(raw, rel)):
            chunk_meta.append({"doc": rel, "chunk": i, "text": c[:900]})
            texts.append(c)
    if not texts:
        _chunks, _matrix = [], None
        _built = True
        return
    embs: list[list[float]] = []
    batch = 32
    for i in range(0, len(texts), batch):
        embs.extend(await models.embed(texts[i:i + batch]))
    _matrix = np.asarray(embs, dtype="float32")
    _matrix /= (np.linalg.norm(_matrix, axis=1, keepdims=True) + 1e-9)
    _chunks = chunk_meta
    _built = True
    events.publish("kb.rebuilt", docs=len(paths), chunks=len(_chunks))
    _dump()


def _dump():
    if _matrix is None:
        return
    np.savez_compressed(_CACHE, mat=_matrix,
                        meta=np.array(json.dumps(_chunks), dtype=object))


def _try_load():
    global _matrix, _chunks, _built
    if _built:
        return
    try:
        z = np.load(_CACHE, allow_pickle=True)
        _chunks = json.loads(str(z["meta"].item()))
        # schema check: cache must carry chunk text, else rebuild
        if not _chunks or "text" not in _chunks[0]:
            raise ValueError("stale cache schema")
        _matrix = z["mat"]
        _built = True
    except Exception:  # noqa: BLE001
        pass


async def ensure_built():
    _try_load()
    if not _built:
        await _rebuild()


async def rebuild():
    await _rebuild()


def store_state() -> dict:
    _try_load()
    return {"built": _built, "chunks": len(_chunks),
            "docs": sorted({c["doc"] for c in _chunks})}


async def search(query: str, k: int = 5) -> list[dict]:
    await ensure_built()
    if not _chunks or _matrix is None:
        return []
    (qemb,) = await models.embed([query])
    q = np.asarray(qemb, dtype="float32")
    q /= (np.linalg.norm(q) + 1e-9)
    scores = (_matrix @ q)
    idx = np.argsort(-scores)[:k]
    hits = []
    for i in idx:
        hits.append({"doc": _chunks[i]["doc"], "chunk": _chunks[i]["chunk"],
                     "score": round(float(scores[i]), 3),
                     "text": _chunks[i]["text"][:900]})
    events.publish("kb.retrieved", query=query[:200], k=len(hits),
                   hits=[{"doc": h["doc"], "score": h["score"]} for h in hits])
    return hits


def read_doc(rel: str) -> str | None:
    """Read a whole knowledge document (safety-checked to stay under KNOWLEDGE)."""
    p = os.path.realpath(os.path.join(config.KNOWLEDGE, rel))
    if not p.startswith(os.path.realpath(config.KNOWLEDGE)):
        return None
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def list_docs() -> list[str]:
    return sorted({c["doc"] for c in _chunks})
