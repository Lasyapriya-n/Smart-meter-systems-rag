#TEST_MODE=true python3.10 sql_to_graph_rag.py
#!/usr/bin/env bash
set -euo pipefail

# Use the Python in your active venv (falls back to system python)
PYTHON="$(command -v python)"

export TEST_MODE=true
exec "$PYTHON" -m backend.rag_engine.sql_to_graph_rag "$@"

