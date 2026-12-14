"""P04 allowlisted marker service (stdlib only, synthetic fixture server).

Serves ONLY two synthetic paths on the isolated internal network:
  * GET /fixture.json  -> small JSON body marking itself synthetic
  * GET /oversized.bin -> body larger than the probe's cap (cap test)

Every other path gets 404. This is not a general egress proxy: it cannot
fetch or relay arbitrary destinations, so "works" here proves only the
allowlisted intra-network path, never internet access.
"""

from __future__ import annotations

import os
import socketserver

FIXTURE_BODY = b'{"synthetic": true, "source": "issue97-p04-marker"}\n'
OVERSIZED_BODY = b"p04-oversized-fixture\n" * 8192  # ~180 KiB > 64 KiB cap


class MarkerHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            request_line = self.rfile.readline(8192).decode("latin-1", "strict")
        except (OSError, UnicodeDecodeError):
            return
        parts = request_line.split()
        path = parts[1] if len(parts) >= 2 else ""
        if path == "/fixture.json":
            body, status = FIXTURE_BODY, "200 OK"
        elif path == "/oversized.bin":
            body, status = OVERSIZED_BODY, "200 OK"
        else:
            body, status = b"not found\n", "404 Not Found"
        header = (
            f"HTTP/1.0 {status}\r\n"
            f"Content-Type: application/octet-stream\r\n"
            f"Content-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n"
        ).encode()
        self.wfile.write(header + body)


class MarkerServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


def serve(port: int) -> None:  # pragma: no cover - blocking server loop
    with MarkerServer(("0.0.0.0", port), MarkerHandler) as server:
        print(f"egress-marker listening on 0.0.0.0:{port}", flush=True)
        server.serve_forever()


def main() -> int:  # pragma: no cover - entrypoint wiring
    port = int(os.environ.get("EGRESS_MARKER_PORT", "8080"))
    serve(port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
