#!/usr/bin/env bash
# run-e2e.sh — run the Bayan Playwright e2e suite using the project-local
# browser cache set up by prepare-dev-env.sh, so browsers are not re-downloaded
# for every runner. Any extra arguments are passed through to `playwright test`.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Real tree is double-nested (Bayan-frontend-main/Bayan-frontend-main) — auto-detect.
if [ -d "$REPO_ROOT/Bayan-frontend-main/Bayan-frontend-main" ]; then
  FRONTEND="$REPO_ROOT/Bayan-frontend-main/Bayan-frontend-main"
else
  FRONTEND="$REPO_ROOT/Bayan-frontend-main"
fi
BROWSERS_DIR="$REPO_ROOT/.cache/ms-playwright"

mkdir -p "$BROWSERS_DIR"
if [ -z "$(ls -A "$BROWSERS_DIR" 2>/dev/null)" ]; then
  if [ -d "$HOME/.cache/ms-playwright" ] && [ -n "$(ls -A "$HOME/.cache/ms-playwright" 2>/dev/null)" ]; then
    cp -a "$HOME/.cache/ms-playwright/." "$BROWSERS_DIR/"
  else
    echo "[run-e2e] Project browser cache empty — downloading Chromium (one-time)…" >&2
    (cd "$FRONTEND" && PLAYWRIGHT_BROWSERS_PATH="$BROWSERS_DIR" pnpm exec playwright install chromium)
  fi
fi

export PLAYWRIGHT_BROWSERS_PATH="$BROWSERS_DIR"
cd "$FRONTEND"
exec pnpm exec playwright test "$@"