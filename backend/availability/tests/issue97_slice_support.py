"""Offline harness for the #97 Phase B vertical slice (test-only).

This module proves the approved design seams without any network, provider,
Notte/SDK, or paid call:

* a pure extractor stub implementing the B1/B2 parse + build seams,
* an in-memory B3 registry candidate (``CANDIDATE`` / ``CREATED_UNEXECUTED``),
* a B5 provenance record carrying digests/sizes only (no session id, browser
  fingerprint, proxy, signed URL, or API key),
* an offline sandbox double that denies sockets and scrubs secrets.

Nothing here is a production activation path: the candidate is never promoted
and the registry never reports an ``ACTIVE`` extraction function for the slice.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import types
import uuid
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

from availability.services.notte_global_contract import (
    FUNCTION_ID,
    FUNCTION_VERSION,
    INTERMEDIARY,
    SCHEMA_VERSION,
    SOURCE,
    build_envelope,
    build_offer_record,
)
from availability.services.source_permissions import (
    NOTTE_FUNCTION_ID,
    NOTTE_FUNCTION_VERSION,
)

PROVENANCE_VERSION = 1
_PROVENANCE_NAMESPACE = uuid.UUID("8f2e4c31-97a9-4f6b-9d2a-3c7b1e5a6d40")
_FIXTURE_PATH = Path(__file__).with_name("fixtures") / "issue97_synthetic_justwatch.json"


def canonical_json(value) -> str:
    """Deterministic JSON used for hashing/provenance, never for transport."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(data) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- #
# B1/B2 seam: pure extractor stub (parse recorded response -> candidate dict)
# --------------------------------------------------------------------------- #
def parse_search_response(transport_response, *, market: str):
    """Parse a recorded JustWatch search ``TransportResponse`` into candidates.

    Pure transform only: it reads the already-fetched bytes and never touches a
    socket, client, or ORM. Returns a candidate dict, not a normalized envelope.
    """
    payload = transport_response.json()
    data = payload.get("data") or {}
    edges = ((data.get("popularTitles") or {}).get("edges")) or []
    identity = {}
    offers = []
    for edge in edges:
        node = edge.get("node") or {}
        content = node.get("content") or {}
        identity = {
            "title": content.get("title"),
            "jw_id": node.get("id"),
            "object_type": node.get("objectType"),
            "release_year": content.get("originalReleaseYear"),
        }
        for offer in node.get("offers") or []:
            package = offer.get("package") or {}
            offers.append(
                {
                    "country": market,
                    "provider": None,
                    "provider_technical_name": package.get("technicalName"),
                    "monetization_type": offer.get("monetizationType"),
                    "available": None,
                }
            )
    return {"identity": identity, "offers": offers, "market": market}


def build_candidate_envelope(candidate):
    """Trusted contract step: candidate -> validated v2 envelope.

    Reuses the canonical builder (dedupe via ``offer_variant_key`` + the shared
    normalizers). The extractor never builds or persists an envelope itself.
    """
    identity = candidate["identity"]
    market = candidate["market"]
    records = [build_offer_record(raw, identity) for raw in candidate["offers"]]
    status = "success_with_offers" if records else "success_empty"
    return build_envelope(
        query={"operation": "search", "document": "GetSearchTitles"},
        identity=identity,
        requested_markets=[market],
        market_statuses={market: status},
        offers=records,
    )


# --------------------------------------------------------------------------- #
# B5 provenance: digests + sizes only, published-safe
# --------------------------------------------------------------------------- #
_REDACTIONS = (
    "session_id",
    "browser_fingerprint",
    "proxy",
    "signed_url",
    "api_key",
)
_FORBIDDEN_TOKENS = (
    "session_id",
    "sessionid",
    "fingerprint",
    "proxy",
    "signed_url",
    "api_key",
    "authorization",
    "cookie",
)


def build_provenance(
    *,
    input_bytes,
    envelope,
    market,
    transport_kind,
    cost_class,
    recorded_at,
    function_id=FUNCTION_ID,
    function_version=FUNCTION_VERSION,
):
    """Build a publishable per-execution provenance record (no restricted data)."""
    if isinstance(input_bytes, str):
        input_bytes = input_bytes.encode("utf-8")
    input_digest = sha256_hex(input_bytes)
    output_json = canonical_json(envelope)
    output_digest = sha256_hex(output_json)
    provenance_id = str(
        uuid.uuid5(
            _PROVENANCE_NAMESPACE,
            "|".join((function_id, function_version, input_digest, output_digest)),
        )
    )
    markets = [market] if isinstance(market, str) else list(market)
    return {
        "provenance_version": PROVENANCE_VERSION,
        "provenance_id": provenance_id,
        "function_id": function_id,
        "function_version": function_version,
        "contract_version": "v2",
        "contract_schema": SCHEMA_VERSION,
        "source": SOURCE,
        "intermediary": INTERMEDIARY,
        "market": markets,
        "transport": transport_kind,
        "cost_class": cost_class,
        "run_id": (envelope.get("function") or {}).get("run_id"),
        "input": {"sha256": input_digest, "bytes": len(input_bytes)},
        "output": {"sha256": output_digest, "bytes": len(output_json.encode("utf-8"))},
        "recorded_at": recorded_at,
        "redactions": list(_REDACTIONS),
    }


def assert_no_restricted_fields(record):
    """Fail if a provenance record leaks a restricted identifier/secret."""
    scanned = {key: value for key, value in record.items() if key != "redactions"}
    flat = canonical_json(scanned).lower()
    offenders = [token for token in _FORBIDDEN_TOKENS if token in flat]
    assert not offenders, f"provenance leaked restricted tokens: {offenders}"
    assert record["run_id"] is None


# --------------------------------------------------------------------------- #
# Offline sandbox double: no sockets, no secrets, no Notte construction
# --------------------------------------------------------------------------- #
class OfflineSandbox:
    """Context manager proving the extractor path needs no network/secrets."""

    def __init__(self):
        self.sockets_denied = 0
        self.notte_constructions = []
        self._stack = ExitStack()

    def _deny(self, *args, **kwargs):
        self.sockets_denied += 1
        raise RuntimeError("network disabled in offline sandbox")

    def _fake_notte_module(self):
        module = types.ModuleType("notte_sdk")
        constructions = self.notte_constructions

        class _Forbidden:
            def __init__(self, *args, **kwargs):
                constructions.append(type(self).__name__)
                raise RuntimeError("Notte must not be constructed in the offline slice")

        _Forbidden.__name__ = "NotteClient"
        module.NotteClient = _Forbidden
        module.Session = _Forbidden
        return module

    def __enter__(self):
        self._stack.enter_context(mock.patch("socket.socket", self._deny))
        self._stack.enter_context(mock.patch("socket.create_connection", self._deny))
        self._stack.enter_context(mock.patch("socket.getaddrinfo", self._deny))
        self._stack.enter_context(mock.patch.dict(os.environ, {}, clear=False))
        os.environ.pop("NOTTE_API_KEY", None)
        self._stack.enter_context(
            mock.patch.dict(sys.modules, {"notte_sdk": self._fake_notte_module()})
        )
        return self

    def __exit__(self, *exc_info):
        return self._stack.__exit__(*exc_info)


# --------------------------------------------------------------------------- #
# B3 registry candidate (in-memory test double; no migration, never ACTIVE)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class RegistryCandidate:
    function_slug: str
    version: int
    state: str
    status: str
    transport_kind: str
    executed_transport: str
    runtime_profile: str
    contract_version: str
    source_sha256: str
    deps_lock_sha256: str
    fixtures_sha256: str
    org_passthrough_id: str
    org_passthrough_version: str
    contract_pin_id: str
    contract_pin_version: str


class InMemoryExtractionRegistry:
    """Slice-only registry double: at most one record per slug, no ACTIVE."""

    def __init__(self):
        self._by_slug = {}

    def register(self, candidate: RegistryCandidate):
        if candidate.state == "ACTIVE":
            raise ValueError("slice candidate must not be ACTIVE")
        self._by_slug[candidate.function_slug] = candidate

    def get(self, slug: str):
        return self._by_slug[slug]

    def active(self, slug: str):
        for candidate in self._by_slug.values():
            if candidate.function_slug == slug and candidate.state == "ACTIVE":
                return candidate
        return None


def _justwatch_passthrough_descriptor() -> str:
    """Approved passthrough descriptor whose digest pins the seed artifact."""
    return canonical_json(
        {
            "endpoint": "https://apis.justwatch.com/graphql",
            "documents": ["GetSearchTitles", "GetTitleNode", "GetPopularTitles",
                          "GetProviders", "GetTitleNode", "GetTitleNode"],
            "header_policy": "no-credentials; allow_redirects=false",
            "transport": "DirectHTTPTransport/selfhosted",
        }
    )


def _fixture_digest() -> str:
    return sha256_hex(_FIXTURE_PATH.read_bytes())


JUSTWATCH_PASSTHROUGH_CANDIDATE = RegistryCandidate(
    function_slug="justwatch-passthrough",
    version=1,
    state="CANDIDATE",
    status="CREATED_UNEXECUTED",
    transport_kind="passthrough",
    executed_transport="DirectHTTPTransport/selfhosted",
    runtime_profile="trusted-direct-http-v1",
    contract_version="v2",
    source_sha256=sha256_hex(_justwatch_passthrough_descriptor()),
    deps_lock_sha256=sha256_hex("no-new-dependencies-slice-v1"),
    fixtures_sha256=_fixture_digest(),
    org_passthrough_id=NOTTE_FUNCTION_ID,
    org_passthrough_version=NOTTE_FUNCTION_VERSION,
    contract_pin_id=FUNCTION_ID,
    contract_pin_version=FUNCTION_VERSION,
)
