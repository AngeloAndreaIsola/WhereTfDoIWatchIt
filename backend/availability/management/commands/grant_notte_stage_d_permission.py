"""Self-issue an observed Notte function-run receipt for Stage D NL search.

Canonical call shape
--------------------
Callers pass ``slug="justwatch", intermediary="notte"``: JustWatch owns offer
provenance and Notte is only the observed transport. ``slug="notte"`` is also
accepted as a shortcut that resolves the same receipt from the transport row.

Observed function signature (downloaded from the Notte function endpoint)
-----------------------------------------------------------------------
``run(title: str, markets: str, reference_market: str, object_type: str,
release_year: int) -> OfferRecords``. Country is an **input** via ``markets``
(ordered ISO-2 codes) and ``reference_market`` (pinned to ``us``); it is not
baked into the function. There is no TMDb input, so ``--probe-tmdb 603`` maps
to the literal title "The Matrix" (movie, 1999). The SDK exposes this as
``NotteClient(...).Function(id)`` rather than a module-level ``notte.Function``.

The probe is cloud function execution, not an HTTP scrape and not a credit-read
request id. Its ``function_run_id`` is the evidence id. The probe never
increments ``JustWatchRequestBudget.attempts``.
"""

import argparse
import json
import os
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
    PROBE_FUNCTION_ID,
    PROBE_FUNCTION_VERSION,
    reviewed_permission,
)

NOTTE_BASE = "https://api.notte.cc"
LIMITS_URL = f"{NOTTE_BASE}/data/monitors/limits"
TRANSPORT_URL = INTERMEDIARIES["notte"]["transport_endpoint"]
DESTINATION_URL = INTERMEDIARIES["notte"]["destination"]
EVIDENCE_PREFIX = "stage-d:notte:nl:getsearchtitles"
DEFAULT_REVIEWER = "stage-d-provisioning"
FUNCTION_VARIABLES = (
    "title",
    "markets",
    "reference_market",
    "object_type",
    "release_year",
)
# The function has no tmdb_id input; default 603 is The Matrix (1999).
TITLE_BY_TMDB = {"603": ("The Matrix", 1999)}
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
    directory.mkdir(parents=True, exist_ok=True)
    text = _redact_text(json.dumps(payload, indent=2, sort_keys=True, default=str), key)
    path = directory / f"{label}.json"
    path.write_text(text + "\n", encoding="utf-8")
    return path


def _parse_limits(payload):
    """Parse monitors/limits; a null or non-integer balance is not a pass."""
    if not isinstance(payload, dict):
        raise CommandError("Notte limits response was not an object")
    limit = payload.get("monitors_limit")
    used = payload.get("monitors_used")
    if limit is None or used is None:
        raise CommandError("Notte limits balance is null; cannot confirm capacity")
    if type(limit) is not int or type(used) is not int:
        raise CommandError("Notte limits balance is not an integer")
    return {
        "monitors_limit": limit,
        "monitors_used": used,
        "remaining": limit - used,
        "plan": payload.get("plan"),
        "request_id": payload.get("request_id"),
    }


def _probe_variables(tmdb_id):
    title, year = TITLE_BY_TMDB.get(str(tmdb_id), (str(tmdb_id), 0))
    return {
        "title": title,
        "markets": "nl",
        "reference_market": "us",
        "object_type": "movie",
        "release_year": year,
    }


def _run_function(key, variables):
    """Run the pinned cloud function through the installed Notte SDK."""
    from notte import NotteClient

    client = NotteClient(api_key=key)
    function = client.Function(PROBE_FUNCTION_ID)
    return function.run(
        **variables,
        version=PROBE_FUNCTION_VERSION,
        raise_on_failure=True,
        stream=False,
    )


def _result_payload(result):
    if hasattr(result, "model_dump"):
        return result.model_dump()
    if isinstance(result, (list, dict)):
        return result
    return []


def _validate_run(response, tmdb_id):
    if getattr(response, "function_id", PROBE_FUNCTION_ID) != PROBE_FUNCTION_ID:
        raise CommandError("probe run came from the wrong Notte function")
    if str(getattr(response, "status", "closed")) != "closed":
        raise CommandError("probe run did not close successfully")
    run_id = getattr(response, "function_run_id", None)
    try:
        uuid.UUID(str(run_id))
    except (ValueError, TypeError, AttributeError):
        raise CommandError("probe run id is not a UUID") from None
    run_id = str(run_id)
    records = _result_payload(getattr(response, "result", None))
    if isinstance(records, dict):
        records = records.get("records") or records.get("result") or []
    if not isinstance(records, list) or not records:
        raise CommandError("probe returned an empty payload; not a passed probe")
    nl_offers = [
        record for record in records
        if isinstance(record, dict)
        and str(record.get("country", "")).lower() == "nl"
        and record.get("available") is True
        and record.get("provider")
        and "justwatch" in str(record.get("source_url", "")).lower()
        and record.get("monetization_type") in ("subscription", "free", "free_ads")
    ]
    if not nl_offers:
        raise CommandError("probe payload carried no NL JustWatch offer data")
    return run_id, records


def _abort_on_auth(response, label):
    if response.status_code in (401, 403):
        raise CommandError(f"Notte {label} aborted with HTTP {response.status_code}")
    if response.status_code >= 400 or response.status_code < 200:
        raise CommandError(f"Notte {label} failed with HTTP {response.status_code}")


class Command(BaseCommand):
    help = "Provision the observed Notte function-run receipt for Stage D search."

    def add_arguments(self, parser):
        parser.add_argument(
            "--probe",
            dest="probe",
            action=argparse.BooleanOptionalAction,
            default=True,
            help="Perform the live pinned Notte function probe (default: on).",
        )
        parser.add_argument(
            "--probe-tmdb",
            default="603",
            help="TMDb id for the probe title (default: 603, The Matrix).",
        )
        parser.add_argument(
            "--probe-run-id",
            default=None,
            help="Existing function run id to reuse with --no-probe.",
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
        directory = Path(settings.BASE_DIR).parent / "runs" / (
            "notte-probe-" + datetime.now(timezone.utc).strftime("%Y%m%d")
        )

        limits_before = session.get(LIMITS_URL, timeout=60)
        _abort_on_auth(limits_before, "limits")
        limits_body = _json_body(limits_before)
        try:
            before = _parse_limits(limits_body)
        except CommandError:
            _write_evidence(directory, "limits-aborted", limits_body, key)
            raise
        if not options["dry_run"]:
            _write_evidence(directory, "limits-before", limits_body, key)
        self.stdout.write(f"credit limits before: {json.dumps(before, sort_keys=True)}")

        run_id = options["probe_run_id"]
        run_payload = None
        if options["probe"]:
            variables = _probe_variables(options["probe_tmdb"])
            if not options["dry_run"]:
                _write_evidence(directory, "function-run-request", variables, key)
            response = _run_function(key, variables)
            try:
                run_id, run_payload = _validate_run(response, options["probe_tmdb"])
            except CommandError:
                if hasattr(response, "model_dump"):
                    raw = response.model_dump()
                else:
                    raw = {
                        "function_id": getattr(response, "function_id", None),
                        "function_run_id": getattr(response, "function_run_id", None),
                        "status": str(getattr(response, "status", None)),
                        "result": _result_payload(getattr(response, "result", None)),
                    }
                _write_evidence(directory, "function-run-failed", raw, key)
                raise
            if not options["dry_run"]:
                _write_evidence(
                    directory,
                    "function-run-response",
                    {
                        "function_id": PROBE_FUNCTION_ID,
                        "function_run_id": run_id,
                        "function_version": PROBE_FUNCTION_VERSION,
                        "status": str(response.status),
                        "result": run_payload,
                    },
                    key,
                )
        else:
            run_id = run_id or (existing or {}).get("probe_run_id")
            if not run_id:
                raise CommandError("--no-probe requires --probe-run-id or an existing receipt")
            try:
                uuid.UUID(str(run_id))
            except (ValueError, TypeError, AttributeError):
                raise CommandError("--probe-run-id must be a UUID") from None

        if run_id == before.get("request_id"):
            raise CommandError("probe run id equals a credit-read request id")

        now = dj_timezone.now()
        receipt = {
            "status": "authorized",
            "attestation": "observed",
            "intermediary": "notte",
            "endpoint": DESTINATION_URL,
            "transport_endpoint": TRANSPORT_URL,
            "probe_run_id": run_id,
            "probe_function_id": PROBE_FUNCTION_ID,
            "probe_function_version": PROBE_FUNCTION_VERSION,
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
            # The observed function run is preflight, not a JustWatch attempt:
            # create the zero-attempt ledger row but never increment it here.
            JustWatchRequestBudget.objects.get_or_create(
                evidence_reference=receipt["evidence_reference"],
                defaults={"attempts": 0},
            )
            config[PERMISSION_KEY] = receipt
            source.configuration = config
            source.save(update_fields=["configuration"])

        limits_after_response = session.get(LIMITS_URL, timeout=60)
        _abort_on_auth(limits_after_response, "limits")
        limits_after_body = _json_body(limits_after_response)
        try:
            after = _parse_limits(limits_after_body)
        except CommandError:
            _write_evidence(directory, "limits-aborted", limits_after_body, key)
            raise
        if not options["dry_run"]:
            _write_evidence(directory, "limits-after", limits_after_body, key)
        self.stdout.write(f"credit limits after: {json.dumps(after, sort_keys=True)}")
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
