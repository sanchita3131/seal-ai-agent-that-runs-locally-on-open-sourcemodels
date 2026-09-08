#!/usr/bin/env bash
# SEAL — local launcher. Starts the on-prem Ollama runtime if needed, then the
# dashboard on http://127.0.0.1:8000. Everything stays on this machine.
set -e
cd "$(dirname "$0")/.."

if ! command -v ollama >/dev/null 2>&1; then
  echo "ollama not found — install with:  brew install ollama"
  exit 1
fi

# start the ollama server on loopback if it isn't already up
if ! curl -s http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  echo "[SEAL] starting local ollama server…"
  nohup ollama serve > /tmp/seal-ollama.log 2>&1 &
  sleep 3
fi

for m in qwen2.5vl:3b qwen2.5-coder:3b nomic-embed-text; do
  if ! ollama list | grep -q "^$m"; then
    echo "[SEAL] pulling $m (one-time, ~local download)…"
    ollama pull "$m"
  fi
done

echo "[SEAL] starting dashboard…"
exec .venv/bin/python -m uvicorn backend.api:app --host 127.0.0.1 --port "${PORT:-8000}"
