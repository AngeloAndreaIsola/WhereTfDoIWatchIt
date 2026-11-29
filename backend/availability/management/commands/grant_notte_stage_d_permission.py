"""Self-issue an observed Notte function-run receipt for Stage D NL search.

Canonical call shape
--------------------
Callers pass ``slug="justwatch", intermediary="notte"``: JustWatch owns offer
provenance and Notte is only the observed transport. ``slug="notte"`` is also
accepted as a shortcut that resolves the same receipt from the transport row.

Observed function signature: title, markets, reference_market, object_type,
release_year. Country is an input via ``markets``; there is no TMDb input.
``--probe-tmdb 603`` maps to The Matrix (movie, 1999). The SDK exposes this as
``NotteClient(...).Function(id)`` rather than a module-level ``notte.Function``.

The receipt separates the authorization declaration from empirical evidence:
a pinned cloud function run and an observed request-count delta. No limits
endpoint is consulted, and the probe never increments a JustWatch budget row.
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
REQUEST_COUNT_URL = f"{NOTTE_BASE}/data/analytics/requests"
RUN_URL = f"{NOTTE_BASE}/functions/{PROBE_FUNCTION_ID}/runs/{{run_id}}"
TRANSPORT_URL = INTERMEDIARIES["notte"]["transport_endpoint"]
DESTINATION_URL = INTERMEDIARIES["notte"]["destination"]
EVIDENCE_PREFIX = "stage-d:notte:nl:getsearchtitles"
DEFAULT_REVIEWER = "stage-d-provisioning"
TITLE_BY_TMDB = {"603": ("The Matrix", 1999)}
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _redact(key):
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
    (directory / f"{label}.json").write_text(text + "\n", encoding="utf-8")


def _abort(response, label):
    if response.status_code in (401, 403):
        raise CommandError(f"Notte {label} aborted with HTTP {response.status_code}")
    if not 200 <= response.status_code < 300:
        raise CommandError(f"Notte {label} failed with HTTP {response.status_code}")


def _request_count(session):
    response = session.get(REQUEST_COUNT_URL, timeout=60)
    _abort(response, "request-count")
    body = _json_body(response)
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        raise CommandError("Notte request-count meter returned an unexpected shape")
    return len(body["data"]), body


def _parse_records(result):
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError as exc:
            raise CommandError("probe result was not decodable JSON") from exc
    if hasattr(result, "model_dump"):
        result = result.model_dump()
    if isinstance(result, dict):
        result = result.get("records") or result.get("result") or []
    if not isinstance(result, list):
        return []
    return result


def _validate_records(records):
    offers = [
        record for record in records
        if isinstance(record, dict)
        and str(record.get("country", "")).lower() == "nl"
        and record.get("available") is True
        and record.get("provider")
        and "justwatch" in str(record.get("source_url", "")).lower()
        and record.get("monetization_type") in ("subscription", "free", "free_ads")
    ]
    if not records:
        raise CommandError("probe returned an empty payload; not a passed probe")
    if not offers:
        raise CommandError("probe payload carried no NL JustWatch offer data")
    return offers


def _resolve_existing_run(session, run_id):
    response = session.get(RUN_URL.format(run_id=run_id), timeout=60)
    _abort(response, "run lookup")
    body = _json_body(response)
    if body.get("function_id") != PROBE_FUNCTION_ID:
        raise CommandError("run belongs to the wrong Notte function")
    if body.get("function_version") != PROBE_FUNCTION_VERSION:
        raise CommandError("run version does not match the pinned version")
    if body.get("status") != "closed":
        raise CommandError("run did not succeed")
    if body.get("error"):
        raise CommandError("run reported an error")
    _validate_records(_parse_records(body.get("result")))
    return body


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
    from notte import NotteClient

    client = NotteClient(api_key=key)
    return client.Function(PROBE_FUNCTION_ID).run(
        **variables,
        version=PROBE_FUNCTION_VERSION,
        raise_on_failure=True,
        stream=False,
    )


def _validate_run(response):
    if getattr(response, "function_id", PROBE_FUNCTION_ID) != PROBE_FUNCTION_ID:
        raise CommandError("probe run came from the wrong Notte function")
    if str(getattr(response, "status", "closed")) != "closed":
        raise CommandError("probe run did not close successfully")
    run_id = getattr(response, "function_run_id", None)
    try:
        uuid.UUID(str(run_id))
    except (ValueError, TypeError, AttributeError):
        raise CommandError("probe run id is not a UUID") from None
    records = _parse_records(getattr(response, "result", None))
    _validate_records(records)
    return str(run_id), records


class Command(BaseCommand):
    help = "Provision the observed Notte function-run receipt for Stage D search."

    def add_arguments(self, parser):
        parser.add_argument(
            "--probe", action="store_true",
            help="Run the pinned Notte function live (explicit, off by default).",
        )
        parser.add_argument(
            "--no-probe", action="store_true",
            help="Reuse --probe-run-id after resolving it against the Notte API.",
        )
        parser.add_argument("--probe-run-id", default=None, help="Existing pinned function run id.")
        parser.add_argument("--probe-tmdb", default="603")
        parser.add_argument("--refresh", action="store_true")
        parser.add_argument("--dry-run", action="store_true", help="Print intent; zero network and zero writes.")

    def handle(self, *args, **options):
        if options["dry_run"] and options["probe"]:
            raise CommandError("--dry-run --probe is not allowed: dry-run performs no network")
        if options["probe"] and options["no_probe"]:
            raise CommandError("--probe and --no-probe are mutually exclusive")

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

        if options["dry_run"]:
            if options["no_probe"] and options["probe_run_id"]:
                self.stdout.write(
                    f"dry-run: --no-probe run {options['probe_run_id']} is UNVERIFIED "
                    "(no API lookup performed)"
                )
            self.stdout.write("dry-run: no network, no writes")
            return

        key = _load_key()
        if not key:
            raise CommandError("NOTTE_API_KEY is missing")
        self.stdout.write(f"Notte key in use: {_redact(key)}")
        session = _session(key)
        directory = Path(settings.BASE_DIR).parent / "runs" / (
            "notte-probe-" + datetime.now(timezone.utc).strftime("%Y%m%d")
        )

        before, before_body = _request_count(session)
        _write_evidence(directory, "request-count-before", before_body, key)
        self.stdout.write(f"request count before: {before}")

        if options["probe"]:
            variables = _probe_variables(options["probe_tmdb"])
            _write_evidence(directory, "function-run-request", variables, key)
            response = _run_function(key, variables)
            try:
                run_id, records = _validate_run(response)
            except CommandError:
                _write_evidence(
                    directory, "function-run-failed",
                    {
                        "function_id": getattr(response, "function_id", None),
                        "function_run_id": getattr(response, "function_run_id", None),
                        "status": str(getattr(response, "status", None)),
                    },
                    key,
                )
                raise
            _write_evidence(
                directory, "function-run-response",
                {
                    "function_id": PROBE_FUNCTION_ID,
                    "function_run_id": run_id,
                    "function_version": PROBE_FUNCTION_VERSION,
                    "status": str(getattr(response, "status")),
                    "result": records,
                },
                key,
            )
        else:
            run_id = options["probe_run_id"]
            if not options["no_probe"] or not run_id:
                raise CommandError("provisioning requires --probe or --no-probe --probe-run-id")
            try:
                uuid.UUID(str(run_id))
            except (ValueError, TypeError, AttributeError):
                raise CommandError("--probe-run-id must be a UUID") from None
            resolved = _resolve_existing_run(session, str(run_id))
            _write_evidence(directory, "resolved-run-response", resolved, key)
            records = _parse_records(resolved.get("result"))

        after, after_body = _request_count(session)
        _write_evidence(directory, "request-count-after", after_body, key)
        self.stdout.write(f"request count after: {after}")
        delta = after - before
        self.stdout.write(f"request count delta: {delta}")

        now = dj_timezone.now()
        reviewer = os.environ.get("STAGE_D_REVIEWER", DEFAULT_REVIEWER)
        receipt = {
            "status": "authorized",
            "intermediary": "notte",
            "endpoint": DESTINATION_URL,
            "transport_endpoint": TRANSPORT_URL,
            "countries": ["NL"],
            "operations": ["search"],
            "maximum_requests": 2,
            "minimum_interval_seconds": 1.0,
            "manifest_digest": MANIFEST_SHA256,
            "evidence_reference": f"{EVIDENCE_PREFIX}:{MANIFEST_SHA256[:16]}",
            "authorization": {
                "declared": True,
                "basis": "observed_notte_function_run",
                "posture": "brokered_egress",
                "scope": {
                    "source": "justwatch",
                    "intermediary": "notte",
                    "countries": ["NL"],
                    "operations": ["search"],
                },
                "stop_conditions": [
                    "digest_mismatch", "authorization_expired", "probe_failure",
                    "request_count_budget_exceeded",
                ],
                "kill_switch_holder": "operator",
                "granted_by": reviewer,
                "valid_from": now.isoformat(),
                "valid_until": (now + timedelta(days=7)).isoformat(),
            },
            "evidence": {
                "probe_runs": [
                    {
                        "run_id": run_id,
                        "function_id": PROBE_FUNCTION_ID,
                        "function_version": PROBE_FUNCTION_VERSION,
                        "probe_tmdb_id": str(options["probe_tmdb"]),
                        "countries": ["NL"],
                        "payload": "nl_offers",
                    }
                ],
                "request_count_delta": {
                    "before": before,
                    "after": after,
                    "delta": delta,
                    "meter": REQUEST_COUNT_URL,
                },
                "function_version": PROBE_FUNCTION_VERSION,
            },
        }

        JustWatchRequestBudget.objects.get_or_create(
            evidence_reference=receipt["evidence_reference"],
            defaults={"attempts": 0},
        )
        config[PERMISSION_KEY] = receipt
        source.configuration = config
        source.save(update_fields=["configuration"])
        self.stdout.write("observed notte receipt written")

    def _refresh(self, source, config, existing, options):
        if not existing or existing.get("intermediary") != "notte":
            raise CommandError("no notte receipt to refresh")
        if existing.get("manifest_digest") != MANIFEST_SHA256:
            raise CommandError("notte receipt digest is stale; provision a new receipt")
        if options["dry_run"]:
            self.stdout.write("dry-run: refresh skipped")
            return
        updated = dict(existing)
        auth = dict(updated.get("authorization") or {})
        auth["valid_until"] = (dj_timezone.now() + timedelta(days=7)).isoformat()
        updated["authorization"] = auth
        updated.pop("valid_until", None)
        config[PERMISSION_KEY] = updated
        source.configuration = config
        source.save(update_fields=["configuration"])
        self.stdout.write("refreshed")
