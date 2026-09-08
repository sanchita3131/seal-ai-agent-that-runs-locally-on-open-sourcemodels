"""Path & constant config. Everything resolves relative to the repo root so the
server can be started from any cwd."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

WORKSPACE = os.path.join(ROOT, "workspace")
INPUTS = os.path.join(WORKSPACE, "inputs")
OUTPUTS = os.path.join(WORKSPACE, "outputs")
SESSIONS = os.path.join(WORKSPACE, "sessions")
UPLOADS = os.path.join(INPUTS, "uploads")
KNOWLEDGE = os.path.join(ROOT, "knowledge")
MEDIA = os.path.join(ROOT, "media", "seed")
STATIC = os.path.join(ROOT, "dashboard", "static")

for _d in (WORKSPACE, INPUTS, OUTPUTS, SESSIONS, UPLOADS):
    os.makedirs(_d, exist_ok=True)

# --- Models -------------------------------------------------------------
# SEAL is model-agnostic: the router maps a task to a model id. New open-weight
# models are added by editing this table + the router hints, nothing else.
OLLAMA_BASE = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
MODELS = {
    "chat":    {"ollama": "qwen2.5vl:3b",       "role": "conversation, document drafting, reasoning, vision"},
    "vision":  {"ollama": "qwen2.5vl:3b",       "role": "image / scanned-doc understanding"},
    "code":    {"ollama": "qwen2.5-coder:3b",   "role": "software engineering"},
    "embed":   {"ollama": "nomic-embed-text",   "role": "knowledge-base retrieval (embeddings)"},
}
DEFAULT_GENERATIVE = "chat"

# --- Sandbox ------------------------------------------------------------
SANDBOX_BLOCKLOG = os.path.join(WORKSPACE, "netguard_sandbox.jsonl")
RUNTIME_DIR = os.path.join(ROOT, "backend", "sandbox_runtime")
