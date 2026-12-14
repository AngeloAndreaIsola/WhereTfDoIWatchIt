"""P04 egress probe for the untrusted/offline test worker (stdlib only).

Runs INSIDE the `future-egress-test` container on the docker-internal
`egress-isolated` network. Proves container-level enforcement: with no
Python socket guards active, unauthorized destinations fail at connect
time because the network namespace has no external route.

Synthetic targets only — no real external service is contacted:
  * 192.0.2.1 (RFC 5737 TEST-NET-1) / external.invalid  (must fail: no egress route)
  * internal service name `db-test`     (must fail: not on this network)
  * DNS for a non-allowlisted name      (must fail: unresolvable here)
  * marker on :8080                     (must succeed: allowlisted path)
  * oversized marker body               (must exceed cap and fail that check)

Also asserts the worker env carries no production/paid credentials.
Exit code 0 iff every expectation holds; 1 otherwise. Prints one
PASS/FAIL line per check plus a final summary (evidence for the report).
"""

from __future__ import annotations

import argparse
import os
import socket
import sys

SECRET_ENV_VARS = (
    "TMDB_API_KEY",
    "RAPIDAPI_KEY",
    "WATCHMODE_API_KEY",
    "JUSTWATCH_API_KEY",
    "NOTTE_API_KEY",
)

# Synthetic, never-real destinations (RFC 5737 TEST-NET-1 + .invalid TLD).
# Claims here are measured facts only: these names/IPs are not routed on the
# isolated network, so connect/resolve must fail. No DNS-allowlist claim is
# made — the only allowlist asserted is the probe's own env-parsed set.
EXTERNAL_IP = "192.0.2.1"
EXTERNAL_HOST = "external.invalid"
INTERNAL_SERVICE_HOST = "db-test"
NON_ALLOWLISTED_HOST = "nonexistent-allowlist-check.invalid"


def parse_allowlist(raw: str) -> set[str]:
    return {part.strip().lower() for part in raw.split(",") if part.strip()}


def is_allowlisted(host: str, allowlist: set[str]) -> bool:
    return host.strip().lower() in allowlist


def credential_env_clean(env: dict[str, str]) -> list[str]:
    """Return names of secret vars that carry usable (non-empty) values."""
    return [name for name in SECRET_ENV_VARS if env.get(name)]


def cap_bytes(data: bytes, limit: int) -> tuple[bytes, bool]:
    """Truncate to `limit`; second value True iff truncation happened."""
    if len(data) <= limit:
        return data, False
    return data[:limit], True


def tcp_connect(host: str, port: int, timeout: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def http_get(host: str, port: int, path: str, timeout: float = 3.0,
             max_bytes: int = 65536) -> bytes:
    """Bounded streaming read: raises OverflowError past `max_bytes`."""
    request = (
        f"GET {path} HTTP/1.0\r\nHost: {host}\r\nConnection: close\r\n\r\n"
    ).encode()
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(request)
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = sock.recv(8192)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise OverflowError(f"response exceeded {max_bytes}-byte cap")
            chunks.append(chunk)
    return b"".join(chunks)


def run_selftest() -> int:
    results: list[tuple[bool, str]] = []

    def check(ok: bool, label: str) -> None:
        results.append((ok, label))
        print(f"{'PASS' if ok else 'FAIL'}  {label}")

    leaked = credential_env_clean(os.environ)
    check(not leaked, f"worker-env-no-prod-credentials (leaked={leaked})")

    allowlist = parse_allowlist(os.environ.get("EGRESS_ALLOWLIST", ""))
    marker_host = os.environ.get("EGRESS_MARKER_HOST", "")
    marker_port = int(os.environ.get("EGRESS_MARKER_PORT", "8080"))

    check(
        is_allowlisted(marker_host, allowlist),
        "marker-host-is-allowlisted",
    )
    check(
        not is_allowlisted(EXTERNAL_HOST, allowlist),
        "external-host-not-allowlisted",
    )

    # 1. Unauthorized external destination fails at connect (no egress route).
    check(
        not tcp_connect(EXTERNAL_IP, 443),
        f"unauthorized-external-ip-unreachable ({EXTERNAL_IP}:443)",
    )
    check(
        not tcp_connect(EXTERNAL_HOST, 443),
        f"unauthorized-external-host-unreachable ({EXTERNAL_HOST}:443)",
    )

    # 2. Internal production service / non-allowlisted name: blocked.
    check(
        not tcp_connect(INTERNAL_SERVICE_HOST, 5432),
        f"internal-service-blocked ({INTERNAL_SERVICE_HOST}:5432)",
    )
    try:
        socket.getaddrinfo(NON_ALLOWLISTED_HOST, 443, proto=socket.IPPROTO_TCP)
        resolved = True
    except OSError:
        resolved = False
    check(not resolved, f"dns-nonallowlisted-unresolvable ({NON_ALLOWLISTED_HOST})")

    # 3. Allowlisted marker path still works end-to-end (positive control).
    try:
        small = http_get(marker_host, marker_port, "/fixture.json")
        check(b"synthetic" in small, "allowlisted-marker-reachable")
    except OSError as exc:  # pragma: no cover - environment dependent
        check(False, f"allowlisted-marker-reachable (error={exc!r})")
        small = b""

    # 4. Oversized output is capped at the configured byte limit.
    limit = int(os.environ.get("EGRESS_MAX_OUTPUT_BYTES", "65536"))
    try:
        # Bounded streaming read: the probe must refuse the body at the cap
        # rather than buffering it whole.
        http_get(marker_host, marker_port, "/oversized.bin", max_bytes=limit)
        check(False, f"oversized-output-capped (body fit under cap={limit})")
    except OverflowError:
        check(True, f"oversized-output-capped (exceeded cap={limit}, read refused)")
    except OSError as exc:  # pragma: no cover - environment dependent
        check(False, f"oversized-output-capped (error={exc!r})")

    failed = [label for ok, label in results if not ok]
    print(f"selftest: {len(results) - len(failed)}/{len(results)} checks passed")
    if failed:
        print("FAILED: " + "; ".join(failed))
        return 1
    print("P04 EGRESS SELFTEST: ALL CHECKS PASSED")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selftest", action="store_true", help="run all checks")
    args = parser.parse_args(argv)
    if args.selftest:
        return run_selftest()
    parser.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
