"""SEAL Router — decides which local model should own a given task.

The router is deliberately a small, transparent classifier (no hidden cloud
decision). It reads the user's request + any attached files, maps it to a task
type and a model, records *why*, and publishes the decision so the dashboard can
show the model being switched per task. Adding a new open-weight model later is
a one-line change to config.MODELS + a rule here.
"""
from __future__ import annotations

import re

from . import config, events

# feature groups -> (task_type, model_key, notes)
_CODE_KW = ["script", "python", "code", "function", "class ",
            "implement", "debug", "refactor", "bug", "test case", "automate",
            "reconcile", "ledger", "csv", "parse", "regex", "api", "command",
            "program", "algorithm", "pandas", "plot", "chart with code",
            "calculate with code", "compute", "tool"]
_VISION_KW = ["scan", "scanned", "photo", "photograph", "handwritten", "handwriting",
              "drawing", "diagram", "pid", "p&id", "image", "picture", "ocr",
              "camera", "inspection report", "read this", "screenshot", "figure",
              "sketch", "blueprint", "read the pdf"]
_DOC_KW = ["approval note", "summarize", "summarise", "draft", "word file", "docx",
           "memo", "report", "minutes", "meeting", "email", "board", "sop",
           "approve", "write-up", "write up", "note", "recommendation", "letter",
           "powerpoint", "pptx", "proposal", "abstract", "executive summary",
           "standard operating", "specification"]
# words that clearly ask for a *file deliverable* (approval note / memo / deck).
# A KB/procedure question (mentions an SOP, "when may", etc.) without one of these
# is a chat question answered from the local knowledge base, not a document job.
_DELIVER_KW = ["approval note", "docx", "word file", "memo", "minutes", "board",
               "powerpoint", "pptx", "letter", "proposal", "write-up", "write up",
               "executive summary", "approval request", "approve"]
# requests to create a file/folder on the real machine (Desktop, Documents, home).
# These must NOT be treated as casual chat: they need the agent tool loop and the
# create_file tool so a real file appears where the user asked.
_FILE_CREATE_KW = ["create a file", "create file", "create files", "write a file",
                   "write file", "make a file", "make file", "new file", "create a folder",
                   "create folder", "create a directory", "make a directory", "make a folder",
                   "new folder", "save a file", "save file", "put a file", "place a file",
                   "on my desktop", "on the desktop", "to my desktop", "to the desktop",
                   "on my documents", "in my documents", "on my home", "in my home folder"]
_IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
_PDF_EXT = (".pdf",)


def _mentions(text: str, words: list[str]) -> list[str]:
    t = text.lower()
    return [w for w in words if w in t]


def route(task_text: str, files: list[str] | None = None) -> dict:
    files = files or []
    low = task_text.lower()
    feats: dict[str, list[str]] = {"code": [], "vision": [], "doc": []}
    feats["code"].extend(_mentions(low, _CODE_KW))
    feats["vision"].extend(_mentions(low, _VISION_KW))
    feats["doc"].extend(_mentions(low, _DOC_KW))

    has_img = any(f.lower().endswith(_IMG_EXT) for f in files)
    has_pdf = any(f.lower().endswith(_PDF_EXT) for f in files)

    # visual media in hand always implies a vision-capable model is available
    if has_img or has_pdf:
        feats["vision"].append("attached image/pdf")

    task_type, model, basis = "chat", "chat", []
    if _mentions(low, _FILE_CREATE_KW) and not (has_img or has_pdf):
        task_type, model, basis = "files", "code", _mentions(low, _FILE_CREATE_KW)[:3]
    elif feats["code"] and not (has_img or has_pdf):
        task_type, model, basis = "code", "code", feats["code"][:3]
    elif feats["vision"] or (has_img or has_pdf):
        task_type, model, basis = "vision", "vision", feats["vision"][:3]
    elif feats["doc"] and any(w in low for w in _DELIVER_KW):
        task_type, model, basis = "document", "chat", feats["doc"][:3]
    else:
        # SOP / procedure / policy questions are knowledge-chat, not document jobs
        basis = ["general conversation"]
        task_type, model = "chat", "chat"

    decision = {
        "task_type": task_type,
        "model": model,
        "model_id": config.MODELS[model]["ollama"],
        "role": config.MODELS[model]["role"],
        "rationale": basis,
        "features": feats,
        "files": files,
    }
    events.publish("router.decision",
                   task_type=task_type, model=model,
                   model_id=config.MODELS[model]["ollama"],
                   rationale=basis,
                   request=task_text[:200])
    return decision
