"""Version-2 extraction contract for global JustWatch availability via Notte.

This module is deliberately pure: it builds and validates the structured JSON
envelope that a Notte function returns, but it never performs a market request.
Global live collection remains a separately reviewed market scope; the current
Stage D authorization is NL-only.

No TMDb identity, WTDW database id, provider mapping, or availability verdict is
created here. Missing source evidence is preserved as ``null`` rather than
invented, and a failed or unqueried market is never reported as unavailable.
"""

from decimal import Decimal
from typing import Any, Iterable, Mapping

from availability.domain.models import offer_variant_key
from availability.services.normalize import (
    normalize_justwatch_offer_type,
    normalize_justwatch_quality,
    parse_availability_timestamp,
)

SCHEMA_VERSION = 2
SOURCE = "justwatch"
INTERMEDIARY = "notte"
FUNCTION_ID = "fe1b97b6-4d60-4371-ab9c-5a52f4f2d973"
FUNCTION_VERSION = "v20261124_150434"

MARKET_STATUSES = frozenset(
    {
        "success_with_offers",
        "success_empty",
        "title_not_found",
        "unsupported_market",
        "failed",
        "partial",
        "not_checked",
    }
)

_OBJECT_TYPE_ALIASES = {
    "movie": "movie",
    "tv-show": "tv-show",
    "tvshow": "tv-show",
    "tv_show": "tv-show",
    "show": "tv-show",
    "series": "tv-show",
    "unknown": "UNKNOWN",
}


def _market_code(value: Any, *, field: str = "market"):
    """Return a normalized ISO 3166-1 alpha-2 code, or ``None`` when blank.

    Malformed input is rejected instead of coerced: ``None`` must never become
    the invented market ``"NONE"``, and an integer must not become ``"7"``.
    """
    if not isinstance(value, str):
        raise ValueError(f"{field} code must be a string, got {type(value).__name__}")
    code = value.strip().upper()
    if not code:
        return None
    if len(code) != 2 or not code.isalpha():
        raise ValueError(f"{field} code must be ISO 3166-1 alpha-2: {value!r}")
    return code


def resolve_markets(markets: Any, supported: Iterable[str]):
    """Resolve ``all_supported`` against an explicit supported-market list.

    Returns ``(requested, unsupported)``. Unsupported codes stay in
    ``requested`` so coverage can report them honestly; they are never silently
    dropped and never turned into an availability verdict. Malformed codes or
    non-string entries raise instead of being coerced into bogus markets.
    """
    supported_codes = []
    for code in supported:
        normalized = _market_code(code, field="supported market")
        if normalized and normalized not in supported_codes:
            supported_codes.append(normalized)

    if isinstance(markets, str):
        token = markets.strip()
        if token.lower() == "all_supported":
            return list(supported_codes), []
        requested = []
        for part in token.split(","):
            code = _market_code(part, field="requested market")
            if code:
                requested.append(code)
    elif isinstance(markets, Iterable) and not isinstance(markets, (bytes, Mapping)):
        requested = []
        for part in markets:
            code = _market_code(part, field="requested market")
            if code:
                requested.append(code)
    else:
        raise ValueError("markets must be 'all_supported', a code, or an iterable of codes")

    unique = list(dict.fromkeys(requested))
    return unique, [code for code in unique if code not in supported_codes]


def normalize_offer_type(value: Any) -> str:
    """Delegate to the repository normalizer; no parallel vocabulary here."""
    return str(normalize_justwatch_offer_type(str(value or "")))


def normalize_quality(value: Any) -> str | None:
    """Delegate to the repository normalizer; unknown reads as no quality."""
    if value is None:
        return None
    normalized = normalize_justwatch_quality(str(value))
    return str(normalized) if normalized else None


def _numeric_price(value: Any):
    """Use only a reported non-negative finite number; never parse a display string."""
    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        if not value.is_finite() or value < 0:
            return None
        return float(value)
    if type(value) in (int, float):
        if value != value or value in (float("inf"), float("-inf")) or value < 0:
            return None
        return value
    return None


def _currency(value: Any):
    if isinstance(value, str) and len(value.strip()) == 3 and value.strip().isalpha():
        return value.strip().upper()
    return None


def _languages(value: Any):
    """Missing -> null, explicit empty list -> empty, ``UNKNOWN`` -> sentinel list."""
    if value is None:
        return None
    if isinstance(value, list):
        return list(value)
    if isinstance(value, str) and value.strip().upper() == "UNKNOWN":
        return ["UNKNOWN"]
    return None


def _typed_text(value: Any):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip()
        return text or None
    if isinstance(value, (int, float)):
        return str(value)
    return None


def _typed_year(value: Any):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _typed_object_type(value: Any):
    if value is None:
        return None
    token = str(value).strip().lower()
    if not token:
        return None
    return _OBJECT_TYPE_ALIASES.get(token, "UNKNOWN")


def _normalize_identity(identity: Mapping[str, Any]) -> dict:
    if not isinstance(identity, Mapping):
        raise ValueError("identity must be a mapping")
    normalized = dict(identity)
    for key in ("title", "original_title"):
        if key in normalized:
            normalized[key] = _typed_text(normalized[key])
    if "jw_id" in normalized:
        normalized["jw_id"] = _typed_text(normalized["jw_id"])
    if "object_type" in normalized:
        normalized["object_type"] = _typed_object_type(normalized["object_type"])
    if "release_year" in normalized:
        normalized["release_year"] = _typed_year(normalized["release_year"])
    return normalized


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parse_availability_timestamp(value)
    except (TypeError, ValueError):
        return False
    return True


def build_offer_record(
    raw: Mapping[str, Any],
    identity: Mapping[str, Any],
    country_names: Mapping[str, str] | None = None,
) -> dict:
    """Map one source-reported offer into the version-2 offer shape."""
    if not isinstance(raw, Mapping):
        raise ValueError("offer must be a mapping")
    identity = _normalize_identity(identity)
    country = _market_code(raw.get("country"), field="offer country")
    if country is None:
        raise ValueError("offer is missing a country code")
    names = country_names or {}
    flags = list(raw.get("flags") or [])

    reported_price = raw.get("reported_price")
    if reported_price is None:
        reported_price = raw.get("price_display")
    raw_price = raw.get("price")
    price = _numeric_price(raw_price)
    raw_currency = raw.get("currency")
    currency = _currency(raw_currency)
    price_error = None
    if price is None and (raw_price is not None or reported_price is not None):
        price_error = "no numeric price reported"
    elif currency is None and raw_currency not in (None, ""):
        price_error = "invalid currency code"

    if raw.get("available") is not None and not isinstance(raw.get("available"), bool):
        flags.append("source_availability_not_boolean")

    title = _typed_text(raw.get("title"))
    if title is None:
        title = _typed_text(identity.get("title"))
    jw_id = _typed_text(raw.get("jw_id"))
    if jw_id is None:
        jw_id = _typed_text(identity.get("jw_id"))
    object_type = _typed_object_type(raw.get("object_type"))
    if object_type is None:
        object_type = _typed_object_type(identity.get("object_type"))
    raw_year = raw.get("release_year")
    if "release_year" in raw:
        release_year = _typed_year(raw_year)
        if release_year is None and raw_year not in (None, ""):
            flags.append("release_year_not_integer")
    else:
        release_year = _typed_year(identity.get("release_year"))

    quality = normalize_quality(raw.get("presentation_type"))
    if quality is None:
        quality = normalize_quality(raw.get("quality"))

    audio_languages = _languages(raw.get("audio_languages"))
    if raw.get("audio_languages") is not None and audio_languages is None:
        flags.append("audio_languages_not_array")
    subtitle_languages = _languages(raw.get("subtitle_languages"))
    if raw.get("subtitle_languages") is not None and subtitle_languages is None:
        flags.append("subtitle_languages_not_array")

    available_from = raw.get("available_from")
    available_until = raw.get("available_until")
    if available_from not in (None, "") and not _valid_timestamp(available_from):
        flags.append("available_from_invalid")
    if available_until not in (None, "") and not _valid_timestamp(available_until):
        flags.append("available_until_invalid")
    if (
        available_from not in (None, "")
        and available_until not in (None, "")
        and _valid_timestamp(available_from)
        and _valid_timestamp(available_until)
        and parse_availability_timestamp(available_from)
        > parse_availability_timestamp(available_until)
    ):
        flags.append("availability_window_inverted")

    record = {
        "title": title,
        "jw_id": jw_id,
        "object_type": object_type,
        "release_year": release_year,
        "country": country,
        "country_name": raw.get("country_name") or names.get(country),
        "available": raw.get("available") if isinstance(raw.get("available"), bool) else None,
        "provider": raw.get("provider"),
        "provider_technical_name": raw.get("provider_technical_name"),
        "package_id": raw.get("package_id"),
        "package_node_id": raw.get("package_node_id"),
        "source_offer_id": raw.get("source_offer_id"),
        "monetization_type": raw.get("monetization_type"),
        "offer_type": normalize_offer_type(raw.get("monetization_type")),
        "presentation_type": raw.get("presentation_type"),
        "quality": quality,
        "video_technology": raw.get("video_technology"),
        "audio_technology": raw.get("audio_technology"),
        "price": price,
        "currency": currency,
        "reported_price": reported_price,
        "price_error": price_error,
        "audio_languages": audio_languages,
        "subtitle_languages": subtitle_languages,
        "deeplink": raw.get("deeplink"),
        "source_url": raw.get("source_url"),
        "available_from": available_from,
        "available_until": available_until,
        "observed_at": raw.get("observed_at"),
        "source": SOURCE,
        "intermediary": INTERMEDIARY,
        "flags": flags,
        "raw_variant": {
            "monetization_type": raw.get("monetization_type"),
            "presentation_type": raw.get("presentation_type"),
            "element_count": raw.get("element_count"),
            "package_id": raw.get("package_id"),
            "source_offer_id": raw.get("source_offer_id"),
        },
    }
    return record


# Previously omitted fields kept as explicit one-field-at-a-time regressions.
# The actual key fingerprints the complete JSON observation, including new fields.
DEDUP_ADDED_FIELDS = (
    "title", "jw_id", "object_type", "release_year",
    "audio_languages", "subtitle_languages", "video_technology", "audio_technology",
    "available_from", "available_until", "observed_at",
    "source", "intermediary", "flags",
    "country_name", "available", "provider_technical_name", "package_node_id",
    "offer_type", "reported_price", "price_error", "source_url", "raw_variant",
)


def _variant_key(offer: Mapping[str, Any]):
    """Reuse the domain's exact JSON fingerprint, including nested variants.

    A selected-field key can silently discard provenance when the schema grows.
    The full observation is already required to be JSON-serializable for v2.
    """
    if not isinstance(offer, Mapping):
        raise ValueError("offer must be a mapping")
    try:
        return offer_variant_key(dict(offer))
    except TypeError as error:
        raise ValueError("offer observation is not JSON-serializable") from error


def dedupe_offers(offers: Iterable[Mapping[str, Any]]) -> list:
    seen, unique = set(), []
    for offer in offers:
        key = _variant_key(offer)
        if key not in seen:
            seen.add(key)
            unique.append(dict(offer))
    return unique


def build_envelope(
    *,
    query: Mapping[str, Any],
    identity: Mapping[str, Any],
    requested_markets: Iterable[str],
    market_statuses: Mapping[str, str],
    offers: Iterable[Mapping[str, Any]],
    errors: Iterable[Any] | None = None,
    function: Mapping[str, Any] | None = None,
    unsupported_markets: Iterable[str] | None = None,
) -> dict:
    """Assemble a versioned result with honest per-market coverage."""
    if not isinstance(query, Mapping):
        raise ValueError("query must be a mapping")
    if not isinstance(market_statuses, Mapping):
        raise ValueError("market_statuses must be a mapping")

    requested = []
    for code in requested_markets:
        normalized = _market_code(code, field="requested market")
        if normalized and normalized not in requested:
            requested.append(normalized)

    unsupported = set()
    for code in (unsupported_markets or []):
        normalized = _market_code(code, field="unsupported market")
        if normalized:
            unsupported.add(normalized)

    statuses = {}
    for code, status in market_statuses.items():
        normalized = _market_code(code, field="market status")
        if normalized is None:
            raise ValueError("market status key cannot be blank")
        if not isinstance(status, str):
            raise ValueError("market status must be a string")
        try:
            _ = status in MARKET_STATUSES
        except TypeError as error:
            raise ValueError("market status must be hashable") from error
        if status not in MARKET_STATUSES:
            raise ValueError("unknown market status: " + str(status))
        if normalized in statuses and statuses[normalized] != status:
            raise ValueError(
                "conflicting market status for " + normalized + ": "
                + str(statuses[normalized]) + " vs " + str(status)
            )
        statuses[normalized] = status
    unknown = set(statuses.values()) - MARKET_STATUSES
    if unknown:
        raise ValueError("unknown market status: " + ", ".join(sorted(map(str, unknown))))

    unrequested = set(statuses) - set(requested)
    if unrequested:
        raise ValueError(
            "market status for unrequested market: " + ", ".join(sorted(unrequested))
        )
    # An explicit unsupported declaration must agree with the unsupported scope,
    # and the scope must stay inside the requested markets.
    out_of_scope = unsupported - set(requested)
    if out_of_scope:
        raise ValueError(
            "unsupported market not requested: " + ", ".join(sorted(out_of_scope))
        )
    for country, status in statuses.items():
        if country in unsupported and status in ("success_with_offers", "success_empty"):
            raise ValueError(f"{country} is unsupported but marked successful")
        # A terminal or partial declaration contradicts unsupported metadata: an
        # unsupported market was never queried, so it cannot carry an observation.
        if country in unsupported and status in (
            "partial", "failed", "title_not_found", "not_checked"
        ):
            raise ValueError(
                f"{country} is unsupported but declares status {status}"
            )
    unsupported.update(
        country for country, status in statuses.items() if status == "unsupported_market"
    )
    # An unsupported code with no explicit status is still unsupported, never an
    # unchecked market: absence of a status must not invent a coverage verdict.
    for country in unsupported:
        statuses.setdefault(country, "unsupported_market")

    records = dedupe_offers(offers)
    raw_by_country = {}
    for record in records:
        raw_by_country.setdefault(record.get("country"), []).append(record)

    # Every status must agree with the source-reported offer records.
    for country, status in statuses.items():
        if status == "success_empty" and raw_by_country.get(country):
            raise ValueError(f"{country} is success_empty but carries offers")
        if status == "title_not_found" and raw_by_country.get(country):
            raise ValueError(f"{country} is title_not_found but carries offers")
        if status == "success_with_offers" and not raw_by_country.get(country):
            raise ValueError(f"{country} is success_with_offers but has no offers")

    # Partial markets are incomplete, but observed offers are still evidence.
    scoped = ("success_with_offers", "success_empty", "partial")
    scope = {
        country for country in requested
        if statuses.get(country) in scoped and country not in unsupported
    }
    excluded = [record for record in records if record.get("country") not in scope]
    records = [record for record in records if record.get("country") in scope]
    result_errors = list(errors or [])
    excluded_by_country = {}
    for record in excluded:
        excluded_by_country.setdefault(record.get("country"), []).append(record)
    for country in sorted(excluded_by_country, key=lambda code: (code is None, str(code))):
        result_errors.append(
            {
                "code": "offers_excluded_from_coverage",
                "country": country,
                "count": len(excluded_by_country[country]),
                "status": statuses.get(country, "not_checked"),
                "reason": (
                    "market was failed, title-not-found, unsupported, not checked, "
                    "or not requested"
                ),
            }
        )

    by_country = {}
    for record in records:
        by_country.setdefault(record.get("country"), []).append(record)

    markets = []
    for country in requested:
        status = statuses.get(country, "not_checked")
        markets.append(
            {
                "country": country,
                "status": status,
                "offer_count": (
                    len(by_country.get(country, []))
                    if status in ("success_with_offers", "success_empty", "partial")
                    else None
                ),
            }
        )

    completed = [
        row["country"] for row in markets
        if row["status"] in ("success_with_offers", "success_empty")
    ]
    with_offers = sorted(
        {record.get("country") for record in records if record.get("country")}, key=str
    )
    no_offers = [row["country"] for row in markets if row["status"] == "success_empty"]
    failed = [row["country"] for row in markets if row["status"] in ("failed", "partial", "title_not_found")]
    not_checked = [
        row["country"] for row in markets
        if row["status"] in ("not_checked", "unsupported_market")
        and row["country"] not in unsupported
    ]
    complete = (
        bool(requested)
        and len(completed) == len(requested)
        and not failed
        and not not_checked
        and not unsupported
    )

    # Coverage arrays and offer counts must agree with the surviving records:
    # markets_with_offers is exactly the set that still carries offers, and the
    # per-market offer_count column sums to total_offers.
    if set(with_offers) != {record.get("country") for record in records if record.get("country")}:
        raise ValueError("markets_with_offers disagrees with surviving offers")
    if sum(row["offer_count"] or 0 for row in markets) != len(records):
        raise ValueError("per-market offer counts disagree with total_offers")

    meta = {
        "id": FUNCTION_ID,
        "version": FUNCTION_VERSION,
        "run_id": None,
    }
    if function:
        meta.update({key: value for key, value in function.items() if key in meta})

    return {
        "schema_version": SCHEMA_VERSION,
        "source": SOURCE,
        "intermediary": INTERMEDIARY,
        "function": meta,
        "query": dict(query),
        "identity": _normalize_identity(identity),
        "coverage": {
            "requested_markets": requested,
            "completed_markets": completed,
            "markets_with_offers": with_offers,
            "markets_with_no_reported_offers": no_offers,
            "failed_markets": failed,
            "unsupported_markets": sorted(unsupported),
            "not_checked_markets": not_checked,
            "complete": complete,
            "total_offers": len(records),
        },
        "markets": markets,
        "offers": records,
        "errors": result_errors,
    }
