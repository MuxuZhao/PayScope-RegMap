#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

# If the recommended local model is installed, connect RegMap to Ollama
# automatically. Otherwise RegMap keeps working in verifiable evidence mode.
default_model="qwen3.6:35b-a3b"
if [[ -z "${REGMAP_MODEL_BASE_URL:-}" ]] \
    && command -v ollama >/dev/null 2>&1 \
    && ollama show "$default_model" >/dev/null 2>&1; then
    export REGMAP_MODEL_BASE_URL="http://127.0.0.1:11434/v1"
    export REGMAP_MODEL_API_KEY="ollama"
    export REGMAP_MODEL_NAME="$default_model"
fi

python3 app.py
