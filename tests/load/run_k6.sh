#!/usr/bin/env bash
# ────────────────────────────────────────────────────────────────────────────
# Run the Bayan k6 load-test suite against a target stack and export a JSON
# summary per scenario under tests/load/results/.
#
# Usage:
#   tests/load/run_k6.sh [auth_load [book_detail_load [search_load [mixed_load]]]]
#
# Environment (all optional):
#   BASE_URL                target API (default http://localhost:8000)
#   TEST_USER_EMAIL         load-test user email
#   TEST_USER_PASSWORD      load-test user password
#   BOOK_IDS                comma-separated book ids for detail/reader scenarios
#   RESULTS_DIR             where per-scenario summaries are written
#   K6_IMAGE                docker k6 image (default grafana/k6:2.2.0)
#   ALLOW_THRESHOLD_FAILURE   1 => report threshold breaches but exit 0
# ────────────────────────────────────────────────────────────────────────────
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LOAD_DIR="$ROOT/tests/load"
RESULTS_DIR="${RESULTS_DIR:-$LOAD_DIR/results}"

BASE_URL="${BASE_URL:-http://localhost:8000}"
TEST_USER_EMAIL="${TEST_USER_EMAIL:-loadtest@example.com}"
TEST_USER_PASSWORD="${TEST_USER_PASSWORD:-LoadTest123!}"
BOOK_IDS="${BOOK_IDS:-1,2,3,4,5,6,7,8,9,10}"

K6_IMAGE="${K6_IMAGE:-grafana/k6:2.2.0}"
ALLOW_THRESHOLD_FAILURE="${ALLOW_THRESHOLD_FAILURE:-0}"

TESTS=("$@")
if [ "${#TESTS[@]}" -eq 0 ]; then
  TESTS=(auth_load book_detail_load search_load mixed_load)
fi

mkdir -p "$RESULTS_DIR"

export BASE_URL TEST_USER_EMAIL TEST_USER_PASSWORD BOOK_IDS

USE_DOCKER=0
if command -v k6 >/dev/null 2>&1; then
  RUN_K6=(k6)
  echo "[load] using local k6"
else
  if ! command -v docker >/dev/null 2>&1; then
    echo "ERROR: neither k6 nor docker is available" >&2
    exit 1
  fi
  USE_DOCKER=1
  echo "[load] using docker image $K6_IMAGE"
  docker image inspect "$K6_IMAGE" >/dev/null 2>&1 || docker pull "$K6_IMAGE"
fi

failures=0

run_test () {
  local test="$1"
  local export_path="$RESULTS_DIR/$test.json"

  echo
  echo "── $test against $BASE_URL ──"

  local exit_code=0
  if [ "$USE_DOCKER" -eq 1 ]; then
    # Make the export path relative to the mounted repo root.
    local rel_path="/bayan/${export_path#"$ROOT/"}"
    docker run --rm --network host \
      -v "$ROOT":/bayan \
      -w /bayan \
      -e BASE_URL -e TEST_USER_EMAIL -e TEST_USER_PASSWORD -e BOOK_IDS \
      "$K6_IMAGE" run \
      "--summary-export=$rel_path" \
      "/bayan/tests/load/$test.js" || exit_code=$?
  else
    k6 run "--summary-export=$export_path" "$LOAD_DIR/$test.js" || exit_code=$?
  fi

  if [ $exit_code -ne 0 ]; then
    if [ -f "$export_path" ]; then
      echo "[load] $test: k6 threshold(s) breached (exit $exit_code); summary captured."
    else
      echo "[load] $test: FAILED to run (exit $exit_code)." >&2
      return $exit_code
    fi
    if [ "$ALLOW_THRESHOLD_FAILURE" != "1" ]; then
      failures=1
    fi
  else
    echo "[load] $test: OK"
  fi
}

for t in "${TESTS[@]}"; do
  run_test "$t" || exit $?
done

echo
echo "── Load-test run complete. Summaries in $RESULTS_DIR ──"

if [ "$failures" -ne 0 ]; then
  echo "[load] One or more scenarios breached their thresholds (p95/error-rate)." >&2
  echo "[load] Re-run with ALLOW_THRESHOLD_FAILURE=1 to record metrics anyway." >&2
  exit 1
fi
exit 0