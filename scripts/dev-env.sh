# Usage: source scripts/dev-env.sh
# Activates the project venv and loads .env into this shell only.
ROOT="$(git rev-parse --show-toplevel)"
source "$ROOT/.venv/bin/activate"
set -a; [ -f "$ROOT/.env" ] && source "$ROOT/.env"; set +a
