#!/bin/sh
# P04: container-level egress enforcement check for the #97 slice.
#
# Boots a DISPOSABLE docker compose project with profile `egress-test`:
#   * `future-egress-test` worker on the `internal: true` network
#     (no external route at the container network-namespace level), and
#   * `egress-marker`, the single allowlisted synthetic fixture service.
# All targets are synthetic/internal; no real external service is contacted.
#
# Exit 0 iff the probe's selftest passes inside the isolated container.
set -eu

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo_root"

project="wtdwi-egress-$$"

cleanup() {
  docker compose -p "$project" -f docker-compose.yml -f docker-compose.test.yml \
    --profile egress-test down --volumes --remove-orphans >/dev/null 2>&1 || true
}
trap cleanup EXIT HUP INT TERM

echo "== compose config (resolved, test profile files only) =="
docker compose -p "$project" -f docker-compose.yml -f docker-compose.test.yml \
  --profile egress-test config --quiet
echo "compose config: OK"

echo "== resolved network must be internal =="
docker compose -p "$project" -f docker-compose.yml -f docker-compose.test.yml \
  --profile egress-test config --format json \
  | python3 -c "import json,sys; c=json.load(sys.stdin); n=c['networks']['egress-isolated']; assert n.get('internal') is True, n; print('egress-isolated internal: OK')"

echo "== probe selftest in isolated worker (network namespace enforced) =="
docker compose -p "$project" -f docker-compose.yml -f docker-compose.test.yml \
  --profile egress-test up -d --build egress-marker
docker compose -p "$project" -f docker-compose.yml -f docker-compose.test.yml \
  --profile egress-test logs --no-log-prefix egress-marker || true
# One-shot run: container exits with the probe's exit code (0 = enforced).
docker compose -p "$project" -f docker-compose.yml -f docker-compose.test.yml \
  --profile egress-test run --rm --no-deps future-egress-test

echo "P04 egress isolation: OK"
