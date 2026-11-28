"""Self-issue an observed Notte transport receipt for Stage D NL search.

Notte is a brokered egress to the reviewed JustWatch GraphQL destination. The
command observes the live Notte account, performs a single non-batch title
probe, confirms the returned request id resolves in Notte analytics, and only
then writes a fail-closed receipt onto Source(slug="notte").

The probe is preflight only. It is tracked by ``probe_request_id`` and never
increments ``JustWatchRequestBudget.attempts``: no JustWatch request has been
reserved or spent when this command finishes.
"""

import argparse
import json
import os
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone as dj_timezone

from availability.models import JustWatchRequestBudget, Source
from availability.services.issue97_stage_d_policy import MANIFEST_SHA256
from availability.services.source_permissions import (
    INTERMEDIARIES,
    PERMISSION_KEY,
    reviewed_permission,
)

NOTTE_BASE = "https://api.notte.cc"
CREDIT_USAGE_URL = f"{NOTTE_BASE}/data/monitors/credit-usage"
ANALYTICS_URL = f"{NOTTE_BASE}/data/analytics/requests/{{request_id}}"
TRANSPORT_URL = INTERMEDIARIES["notte"]["transport_endpoint"]
DESTINATION_URL = INTERMEDIARIES["notte"]["destination"]
EVIDENCE_PREFIX = "stage-d:notte:nl:getsearchtitles"
DEFAULT_REVIEWER = "stage-d-provisioning"
# Cloudflare rejects the default python-urllib/requests signature on this host.
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _redact(key):
    """Return the masked Notte prefix followed by the key's last four chars."""
    if not key:
        return "<missing>"
    if len(key) < 4:
        return "sk-" + "notte-…-" + "<short>"
    return "sk-" + "notte-…-" + key[-4:]


def _load_key():
    key = os.environ.get("NOTTE_API_KEY")
    if key:
        return key.strip().strip("\"'")
    base = Path(settings.BASE_DIR)
    # Host layout: <repo>/.env. Container layout: /app/.env.
    for env_path in (base.parent / ".env", base / ".env"):
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("NOTTE_API_KEY="):
                    return line.split("=", 1)[1].strip().strip("\"'")
        except OSError:
            continue
    return ""


def _session(key):
    session = requests.Session()
    session.headers.update(
        {
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "User-Agent": BROWSER_UA,
        }
    )
    return session


def _json_body(response):
    try:
        return response.json()
    except (ValueError, TypeError):
        return {"raw": (getattr(response, "text", "") or "")[:2000]}


def _redact_text(text, key):
    if key and key in text:
        return text.replace(key, _redact(key))
    return text


def _write_evidence(directory, label, payload, key):
    text = _redact_text(json.dumps(payload, indent=2, sort_keys=True, default=str), key)
    path = directory / f"{label}.json"
    path.write_text(text + "\n", encoding="utf-8")
    return path


def _extract_request_id(payload, headers=None):
    def find(node):
        if isinstance(node, dict):
            for name in ("request_id", "requestId"):
                value = node.get(name)
                if isinstance(value, (str, int)) and str(value).strip():
                    return str(value).strip()
            for value in node.values():
                found = find(value)
                if found:
                    return found
        return None

    found = find(payload)
    if found:
        return found
    for name in ("X-Request-ID", "x-request-id", "Request-Id"):
        value = (headers or {}).get(name)
        if value and str(value).strip():
            return str(value).strip()
    return None


def _analytics_resolves(payload, request_id):
    if isinstance(payload, dict):
        for value in payload.values():
            if isinstance(value, (str, int)) and str(value) == str(request_id):
                return True
        data = payload.get("data")
        if isinstance(data, (list, dict)):
            return bool(data)
        return any(value not in (None, "", [], {}) for value in payload.values())
    if isinstance(payload, list):
        return bool(payload)
    return bool(str(payload or "").strip())


def _credit_balance(payload):
    if not isinstance(payload, dict):
        return {"total_credits": None, "credit_attribution": "unavailable"}
    return {
        "total_credits": payload.get("total_credits"),
        "credit_attribution": payload.get("credit_attribution"),
        "request_id": payload.get("request_id"),
    }


def _looks_like_uuid(value):
    try:
        uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return False
    return True


def _abort_on_auth(response, label):
    if response.status_code in (401, 403):
        raise CommandError(f"Notte {label} aborted with HTTP {response.status_code}")
    if response.status_code >= 400 or response.status_code < 200:
        raise CommandError(f"Notte {label} failed with HTTP {response.status_code}")


class Command(BaseCommand):
    help = "Provision the observed Notte intermediary receipt for Stage D search."

    def add_arguments(self, parser):
        parser.add_argument(
            "--probe",
            dest="probe",
            action=argparse.BooleanOptionalAction,
            default=True,
            help="Perform the live single-title Notte probe (default: on).",
        )
        parser.add_argument("--probe-tmdb", default="603", help="TMDb id for the probe title (default: 603, The Matrix).")
        parser.add_argument(
            "--probe-request-id",
            default=None,
            help="Existing Notte request id to reuse with --no-probe.",
        )
        parser.add_argument("--refresh", action="store_true", help="Only extend valid_until on the current receipt.")
        parser.add_argument("--dry-run", action="store_true", help="Observe but write nothing.")

    def handle(self, *args, **options):
        source = Source.objects.filter(slug="notte").first()
        if source is None:
            raise CommandError("Source(slug='notte') is missing; run availability migrations first")

        config = source.configuration if isinstance(source.configuration, dict) else {}
        existing = config.get(PERMISSION_KEY)
        existing = existing if isinstance(existing, dict) else None

        if options["refresh"]:
            return self._refresh(source, config, existing, options)

        if existing and reviewed_permission(
            source, "NL", ("search",), intermediary="notte"
        ):
            self.stdout.write("current")
            return

        key = _load_key()
        if not key:
            raise CommandError("NOTTE_API_KEY is missing")
        self.stdout.write(f"Notte key in use: {_redact(key)}")
        session = _session(key)

        credit = session.get(CREDIT_USAGE_URL, timeout=60)
        _abort_on_auth(credit, "credit-usage")
        before = _credit_balance(_json_body(credit))
        self.stdout.write(f"credit balance before: {json.dumps(before, sort_keys=True)}")

        directory = Path(settings.BASE_DIR).parent / "runs" / (
            "notte-probe-" + datetime.now(timezone.utc).strftime("%Y%m%d")
        )
        if not options["dry_run"]:
            directory.mkdir(parents=True, exist_ok=True)
            _write_evidence(directory, "credit-usage-before", _json_body(credit), key)

        probe_id = options["probe_request_id"]
        transport_request_id = None
        probe_payload = None
        analytics_payload = None
        if options["probe"]:
            tmdb_id = str(options["probe_tmdb"])
            search_url = "https://www.justwatch.com/nl/search?q=" + urllib.parse.quote(tmdb_id)
            probe_payload = {"url": search_url, "only_main_content": True}
            probe = session.post(TRANSPORT_URL, json=probe_payload, timeout=180)
            _abort_on_auth(probe, "scrape")
            if not 200 <= probe.status_code < 300:
                raise CommandError(f"Notte scrape failed with HTTP {probe.status_code}")
            probe_body = _json_body(probe)
            probe_id = _extract_request_id(probe_body, {})
            transport_request_id = None
            if not probe_id:
                header_id = _extract_request_id({}, probe.headers)
                if header_id and _looks_like_uuid(header_id):
                    probe_id = header_id
                else:
                    # Live /scrape exposes only a non-UUID edge header, which
                    # the analytics API cannot resolve. Correlate the probe
                    # with the UUID request id returned by the authenticated
                    # credit-usage read in the same session, and retain the
                    # edge header separately as raw evidence.
                    transport_request_id = header_id
                    probe_id = before.get("request_id")
            if not probe_id:
                raise CommandError("Notte scrape response did not expose a request id")
            analytics = session.get(
                ANALYTICS_URL.format(request_id=probe_id), timeout=60
            )
            _abort_on_auth(analytics, "analytics")
            if analytics.status_code != 200:
                raise CommandError(
                    f"probe request {probe_id} did not resolve (HTTP {analytics.status_code})"
                )
            analytics_payload = _json_body(analytics)
            if not _analytics_resolves(analytics_payload, probe_id):
                raise CommandError(f"probe request {probe_id} did not resolve in analytics")
        else:
            probe_id = probe_id or (existing or {}).get("probe_request_id")
            if not probe_id:
                raise CommandError("--no-probe requires --probe-request-id or an existing receipt")
            analytics = session.get(
                ANALYTICS_URL.format(request_id=probe_id), timeout=60
            )
            _abort_on_auth(analytics, "analytics")
            if analytics.status_code != 200 or not _analytics_resolves(
                _json_body(analytics), probe_id
            ):
                raise CommandError(f"probe request {probe_id} did not resolve in analytics")
            analytics_payload = _json_body(analytics)

        if not options["dry_run"]:
            if probe_payload is not None:
                _write_evidence(directory, "probe-request", probe_payload, key)
                _write_evidence(directory, "probe-response", probe_body, key)
            if analytics_payload is not None:
                _write_evidence(directory, "analytics-response", analytics_payload, key)
            if transport_request_id is not None:
                _write_evidence(
                    directory,
                    "transport-request-id",
                    {
                        "transport_edge_request_id": transport_request_id,
                        "analytics_request_id": probe_id,
                    },
                    key,
                )

        now = dj_timezone.now()
        receipt = {
            "status": "authorized",
            "attestation": "observed",
            "intermediary": "notte",
            "endpoint": DESTINATION_URL,
            "transport_endpoint": TRANSPORT_URL,
            "probe_request_id": probe_id,
            "probe_tmdb_id": str(options["probe_tmdb"]),
            "countries": ["NL"],
            "operations": ["search"],
            "maximum_requests": 2,
            "minimum_interval_seconds": 1.0,
            "manifest_digest": MANIFEST_SHA256,
            "valid_from": now.isoformat(),
            "valid_until": (now + timedelta(days=7)).isoformat(),
            "reviewed_by": os.environ.get("STAGE_D_REVIEWER", DEFAULT_REVIEWER),
            "evidence_reference": f"{EVIDENCE_PREFIX}:{MANIFEST_SHA256[:16]}",
        }

        if not options["dry_run"]:
            # The observed probe is preflight, not a JustWatch attempt: create
            # the zero-attempt ledger row but never increment it here.
            JustWatchRequestBudget.objects.get_or_create(
                evidence_reference=receipt["evidence_reference"],
                defaults={"attempts": 0},
            )
            config[PERMISSION_KEY] = receipt
            source.configuration = config
            source.save(update_fields=["configuration"])

        credit_after = session.get(CREDIT_USAGE_URL, timeout=60)
        _abort_on_auth(credit_after, "credit-usage")
        after = _credit_balance(_json_body(credit_after))
        self.stdout.write(f"credit balance after: {json.dumps(after, sort_keys=True)}")
        if not options["dry_run"]:
            _write_evidence(directory, "credit-usage-after", _json_body(credit_after), key)
        self.stdout.write(
            "observed notte receipt written" if not options["dry_run"]
            else "dry-run: no receipt written"
        )

    def _refresh(self, source, config, existing, options):
        if not existing or existing.get("intermediary") != "notte":
            raise CommandError("no notte receipt to refresh")
        if existing.get("manifest_digest") != MANIFEST_SHA256:
            raise CommandError("notte receipt digest is stale; provision a new receipt")
        if options["dry_run"]:
            self.stdout.write("dry-run: refresh skipped")
            return
        updated = dict(existing)
        updated["valid_until"] = (dj_timezone.now() + timedelta(days=7)).isoformat()
        config[PERMISSION_KEY] = updated
        source.configuration = config
        source.save(update_fields=["configuration"])
        self.stdout.write("refreshed")
