"""Probe one JustWatch title lookup through the Notte egress."""
from __future__ import annotations

import hashlib
import json
import traceback
from datetime import datetime, timezone as stdlib_timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from availability.sources import ContentRequest, source_registry
from tracker.models import Movie

# Keep new diagnostic evidence out of the tracked documentation tree.
EVIDENCE_DIR = Path("runs/justwatch-probes")
SECRET_HEADERS = {"authorization", "x-api-key", "apikey", "cookie", "x-rapidapi-key"}

VERDICTS = {
    "offers": (0, "offers observed"),
    "edges_empty": (2, "200 with empty edges: variables likely never reached the query"),
    "errors": (3, "GraphQL errors present"),
    "html": (4, "non-JSON body (interstitial)"),
    "client_reject": (7, "edges present but adapter produced no offers"),
}


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sanitize(headers):
    return {k: ("<redacted>" if k.lower() in SECRET_HEADERS else v) for k, v in headers.items()}


def _collect_tmdb_ids(payload):
    found = set()
    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("tmdbId", "tmdb_id"):
                    if type(value) is int and value > 0:
                        found.add(value)
                    elif isinstance(value, str) and value.isdecimal() and len(value) <= 18:
                        parsed = int(value)
                        if parsed > 0:
                            found.add(parsed)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk(payload)
    return found


def _edges(payload):
    if not isinstance(payload, dict):
        return []
    data = payload.get("data") or {}
    for key in ("popularTitles", "searchTitles"):
        node = data.get(key)
        if isinstance(node, dict) and isinstance(node.get("edges"), list):
            return node["edges"]
    return []


class Command(BaseCommand):
    help = "Probe one JustWatch title lookup through the Notte egress."

    def add_arguments(self, parser):
        parser.add_argument("--tmdb-id", type=int)
        parser.add_argument("--title")
        parser.add_argument("--year", type=int)
        parser.add_argument("--content-type", default="movie", choices=["movie", "series"])
        parser.add_argument("--country", default="")
        parser.add_argument("--write", action="store_true")
        parser.add_argument("--clear-cache", action="store_true")
        parser.add_argument("--raw", action="store_true")
        parser.add_argument("--variables", default="{}")
        parser.add_argument("--diff-country", default="")
        parser.add_argument("--query-file", default="")
        parser.add_argument("--max-body", type=int, default=600)
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--no-evidence", action="store_true")

    def _policy(self):
        try:
            from availability.services.issue97_stage_d_policy import load_policy
            return load_policy() or {}
        except Exception as exc:
            self.stderr.write(f"load_policy() raised: {exc!r}")
            return {}

    def _query(self, options):
        if options["query_file"]:
            text = Path(options["query_file"]).read_text()
            return text, f"file:{options['query_file']}"
        policy = self._policy()
        for key in ("query", "document", "search_titles_query", "graphql", "document_text"):
            value = policy.get(key)
            if isinstance(value, str) and value.strip():
                return value, f"policy[{key}]"
        for module_name in ("availability.sources.justwatch_client", "availability.sources.justwatch"):
            try:
                module = __import__(module_name, fromlist=["_"])
            except Exception:
                continue
            for attr in ("SEARCH_TITLES_QUERY", "SEARCH_QUERY"):
                value = getattr(module, attr, None)
                if isinstance(value, str) and value.strip():
                    return value, f"{module_name}.{attr}"
        raise CommandError("could not resolve GraphQL document; pass --query-file")

    def _movie(self, options):
        if options["tmdb_id"]:
            movie = Movie.objects.filter(
                tmdb_id=options["tmdb_id"], content_type=options["content_type"]
            ).first()
            if movie:
                return movie
            if not options["title"]:
                raise CommandError(f"no Movie with tmdb_id={options['tmdb_id']}")
            return Movie(tmdb_id=options["tmdb_id"], title=options["title"], year=options["year"], content_type=options["content_type"])
        if not options["title"]:
            raise CommandError("pass --tmdb-id or --title")
        return Movie(tmdb_id=None, title=options["title"], year=options["year"], content_type=options["content_type"])

    def _country(self, options):
        if options["country"]:
            return options["country"].strip().upper()
        try:
            from tracker.services.preferences import resolve_source_country
            resolved = resolve_source_country()
        except Exception:
            resolved = None
        if not resolved:
            raise CommandError("no country given and none in preferences")
        return resolved.upper()

    def _send_raw_query(self, *, query, variables, movie, country):
        """Use the same documented, budgeted client route as normal title fetches."""
        from availability.sources.justwatch_client import (
            DEFAULT_HEADERS,
            DEFAULT_TIMEOUT,
            GRAPHQL_URL,
            SEARCH_TITLES_QUERY,
            _requests_post,
        )

        expected_type = "MOVIE" if movie.content_type == "movie" else "SHOW"
        if query != SEARCH_TITLES_QUERY:
            raise CommandError("raw probes require the exact reviewed GetSearchTitles document")
        if not isinstance(variables, dict) or variables.get("country") != country:
            raise CommandError("raw probe country must match the explicitly requested country")
        if type(variables.get("first")) is not int or not 1 <= variables["first"] <= 20:
            raise CommandError("raw probe page size must be between 1 and 20")
        if variables.get("offset") not in (None, 0):
            raise CommandError("raw probe offset must be zero")
        for filter_name in ("popularTitlesFilter", "searchTitlesFilter"):
            title_filter = variables.get(filter_name)
            if not isinstance(title_filter, dict) or (
                title_filter.get("searchQuery") != movie.title
                or title_filter.get("objectTypes") != [expected_type]
            ):
                raise CommandError(f"raw probe {filter_name} must target this exact title/type")

        payload = {
            "query": query,
            "operationName": "GetSearchTitles",
            "variables": variables,
        }
        return _requests_post(
            GRAPHQL_URL, json=payload, headers=DEFAULT_HEADERS, timeout=DEFAULT_TIMEOUT
        )

    def _install_recorder(self, captured):
        import availability.sources.justwatch_transport as transport
        real = transport.post_once
        targets = [transport]
        for module_name in ("availability.sources.justwatch", "availability.sources.justwatch_client"):
            try:
                module = __import__(module_name, fromlist=["_"])
            except Exception:
                continue
            if getattr(module, "post_once", None) is real:
                targets.append(module)
        def recorder(url, *args, **kwargs):
            captured["url"] = url
            captured["payload"] = kwargs.get("json")
            captured["headers"] = dict(kwargs.get("headers") or {})
            response = real(url, *args, **kwargs)
            captured["status"] = getattr(response, "status_code", None)
            body = getattr(response, "text", None)
            if body is None:
                content = getattr(response, "content", b"") or b""
                body = content.decode("utf-8", "replace") if isinstance(content, bytes) else str(content)
            captured["body"] = body
            return response
        originals = []
        for target in targets:
            originals.append((target, target.post_once))
            target.post_once = recorder
        return originals

    def handle(self, *args, **options):
        from availability.services.source_permissions import PERMISSION_MODE
        import availability.sources.justwatch_transport as transport

        if not settings.DEBUG:
            raise CommandError("Notte diagnostics are local/development-only (DJANGO_DEBUG=1 required)")
        if options["force"]:
            raise CommandError("--force cannot bypass the egress or reviewed-document guards")
        egress = getattr(transport, "EGRESS_MODE", None)
        if egress != "notte":
            raise CommandError(f"AVAILABILITY_EGRESS is {egress!r}; set AVAILABILITY_EGRESS=notte")
        if PERMISSION_MODE != "open":
            self.stderr.write(f"warning: AVAILABILITY_PERMISSION_MODE is {PERMISSION_MODE!r}")

        country = self._country(options)
        movie = self._movie(options)
        query, query_source = self._query(options)
        query_hash = _sha(query)

        policy = self._policy()
        pinned = policy.get("document_sha256")
        if pinned and pinned != query_hash:
            raise CommandError("document drift; re-review the query before probing")

        if options["clear_cache"]:
            from tracker.models import TitleAvailabilityCheck
            if movie.pk:
                deleted, _ = TitleAvailabilityCheck.objects.filter(movie=movie, source="justwatch", country=country, content_type=movie.content_type).delete()
                self.stdout.write(f"cleared {deleted} cache row(s)")

        captured = {}
        record = {
            "started_at": timezone.now().isoformat(),
            "country": country, "content_type": movie.content_type,
            "tmdb_id": movie.tmdb_id, "title": movie.title, "year": movie.year,
            "permission_mode": PERMISSION_MODE, "egress_mode": egress,
            "query_source": query_source, "query_sha256": query_hash, "pinned_sha256": pinned,
        }

        result = None
        try:
            if options["raw"]:
                variables = json.loads(options["variables"])
                payload = {"query": query, "operationName": "GetSearchTitles", "variables": variables}
                captured["payload"] = payload
                from availability.sources.justwatch_client import GRAPHQL_URL
                captured["url"] = GRAPHQL_URL
                response = self._send_raw_query(
                    query=query, variables=variables, movie=movie, country=country
                )
                captured["status"] = response.status_code
                captured["body"] = response.text
                from availability.sources.justwatch_client import DEFAULT_HEADERS
                captured["headers"] = dict(DEFAULT_HEADERS)
            else:
                originals = self._install_recorder(captured)
                try:
                    source = source_registry.get("justwatch")
                    request = ContentRequest.from_content(movie)
                    result = source.fetch(request, country=country)
                finally:
                    for target, original in originals:
                        target.post_once = original
        except Exception:
            traceback.print_exc()
            raise CommandError("probe raised")

        body = captured.get("body") or ""
        payload = captured.get("payload") or {}
        variables = payload.get("variables") if isinstance(payload, dict) else None

        record.update({
            "url": captured.get("url"), "request_headers": _sanitize(captured.get("headers") or {}),
            "forwarded_variables": variables,
            "forwarded_variable_keys": sorted(variables) if isinstance(variables, dict) else None,
            "query_sha256_sent": _sha(payload.get("query", "")) if isinstance(payload, dict) else None,
            "status": captured.get("status"), "body_sha256": _sha(body),
            "body_length": len(body),
        })

        try:
            parsed = json.loads(body)
        except Exception:
            parsed = None
        edges = _edges(parsed) if parsed else []
        record["edge_count"] = len(edges)
        record["graphql_errors"] = (parsed or {}).get("errors") if isinstance(parsed, dict) else None
        record["tmdb_ids"] = sorted(_collect_tmdb_ids(parsed)) if parsed else []

        self.stdout.write(f"url              {captured.get('url')}")
        self.stdout.write(f"status           {captured.get('status')}")
        self.stdout.write(f"query_source     {query_source}")
        self.stdout.write(f"variables sent   {json.dumps(variables, sort_keys=True)}")
        self.stdout.write(f"edges            {len(edges)}")
        if record["tmdb_ids"]:
            self.stdout.write(f"tmdbIds in body  {record['tmdb_ids']}")
        if record["graphql_errors"]:
            self.stdout.write("graphql errors:")
            self.stdout.write(json.dumps(record["graphql_errors"], indent=2)[:1200])
        self.stdout.write(f"body sha256      {record['body_sha256']}")
        self.stdout.write("body:")
        self.stdout.write(body[:options["max_body"]])

        if options["diff_country"] and isinstance(variables, dict):
            other = options["diff_country"].strip().upper()
            mutated = {k: (other if k.lower() == "country" else v) for k, v in variables.items()}
            self.stdout.write(f"\ndiff: same payload with country={other}")
            response = self._send_raw_query(
                query=payload["query"], variables=mutated, movie=movie, country=other,
            )
            try:
                other_ids = sorted(_collect_tmdb_ids(json.loads(response.text)))
            except Exception:
                other_ids = []
            record["diff_country"] = other
            record["diff_tmdb_ids"] = other_ids
            self.stdout.write(f"tmdbIds {other}  {other_ids}")
            if other_ids == record["tmdb_ids"]:
                self.stdout.write("identical sets are inconclusive; inspect country forwarding and offer evidence")

        if options["write"]:
            from availability.services.refresh import AvailabilityRefreshService
            service = AvailabilityRefreshService(source=source_registry.get("justwatch"))
            written = service.refresh_content(movie, country=country)
            record["written"] = {
                "discovered": written.discovered, "created": written.created,
                "sync_runs": [run.pk for run in written.sync_runs],
            }
            self.stdout.write(f"\nwrite: discovered={written.discovered} created={written.created} sync_runs={record['written']['sync_runs']}")

        if result is not None:
            record["adapter"] = {
                "contents": len(getattr(result, "contents", ()) or ()),
                "offers": len(getattr(result, "offers", ()) or ()),
                "sync_mode": str(getattr(result, "sync_mode", "")),
            }
            self.stdout.write(f"adapter: contents={record['adapter']['contents']} offers={record['adapter']['offers']}")

        # verdict
        status = captured.get("status")
        if parsed is None:
            verdict, code = VERDICTS["html"]
        elif record["graphql_errors"]:
            verdict, code = VERDICTS["errors"]
        elif not edges:
            verdict, code = VERDICTS["edges_empty"]
        elif result is not None and not getattr(result, "offers", None):
            verdict, code = VERDICTS["client_reject"]
        else:
            verdict, code = VERDICTS["offers"]

        record["verdict"] = verdict
        record["exit_code"] = code
        if not options["no_evidence"]:
            EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(stdlib_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            path = EVIDENCE_DIR / f"justwatch-notte-probe-{stamp}.json"
            path.write_text(json.dumps(record, indent=2, sort_keys=True))
            self.stdout.write(f"evidence         {path}")
        self.stdout.write(f"\nVERDICT {code}: {verdict}")
        if code:
            raise SystemExit(code)
