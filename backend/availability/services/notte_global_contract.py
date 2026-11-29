"""Version-2 extraction contract for global JustWatch availability via Notte.

This module is deliberately pure: it builds and validates the structured JSON
envelope that a Notte function returns, but it never performs a market request.
Global live collection remains a separately reviewed market scope; the current
Stage D authorization is NL-only.

No TMDb identity, WTDW database id, provider mapping, or availability verdict is
created here. Missing source evidence is preserved as ``null`` rather than
invented, and a failed or unqueried market is never reported as unavailable.
"""

from typing import Any, Iterable, Mapping

from availability.domain.models import offer_variant_key
from availability.services.normalize import (
    normalize_justwatch_offer_type,
    normalize_justwatch_quality,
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

def resolve_markets(markets: Any, supported: Iterable[str]):
    """Resolve ``all_supported`` against an explicit supported-market list.

    Returns ``(requested, unsupported)``. Unsupported codes stay in
    ``requested`` so coverage can report them honestly; they are never silently
    dropped and never turned into an availability verdict.
    """
    supported_codes = []
    for code in supported:
        code = str(code).strip().upper()
        if code and code not in supported_codes:
            supported_codes.append(code)

    if isinstance(markets, str):
        token = markets.strip()
        if token.lower() == "all_supported":
            return list(supported_codes), []
        requested = [part.strip().upper() for part in token.split(",") if part.strip()]
    elif isinstance(markets, Iterable) and not isinstance(markets, (bytes, Mapping)):
        requested = [str(part).strip().upper() for part in markets if str(part).strip()]
    else:
        raise ValueError("markets must be 'all_supported', a code, or an iterable of codes")

    unique = []
    for code in requested:
        if code not in unique:
            unique.append(code)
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
    """Use only a reported numeric value; never parse a localized display string."""
    if type(value) in (int, float) and value == value and value not in (float("inf"), float("-inf")):
        return value
    return None


def _currency(value: Any):
    if isinstance(value, str) and len(value.strip()) == 3 and value.strip().isalpha():
        return value.strip().upper()
    return None


def _languages(value: Any):
    # Missing -> null. An explicit empty list is preserved as "no languages".
    if value is None:
        return None
    if isinstance(value, list):
        return list(value)
    return None


def build_offer_record(
    raw: Mapping[str, Any],
    identity: Mapping[str, Any],
    country_names: Mapping[str, str] | None = None,
) -> dict:
    """Map one source-reported offer into the version-2 offer shape."""
    if not isinstance(raw, Mapping):
        raise ValueError("offer must be a mapping")
    country = str(raw.get("country") or "").strip().upper()
    names = country_names or {}
    flags = list(raw.get("flags") or [])
    reported_price = raw.get("reported_price") or raw.get("price_display")
    price = _numeric_price(raw.get("price"))
    price_error = None
    if reported_price is not None and price is None:
        price_error = "no numeric price reported"
    if raw.get("available") is not None and not isinstance(raw.get("available"), bool):
        flags.append("source_availability_not_boolean")

    record = {
        "title": raw.get("title") or identity.get("title"),
        "jw_id": raw.get("jw_id") or identity.get("jw_id"),
        "object_type": raw.get("object_type") or identity.get("object_type"),
        "release_year": raw.get("release_year", identity.get("release_year")),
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
        "quality": normalize_quality(raw.get("presentation_type") or raw.get("quality")),
        "video_technology": raw.get("video_technology"),
        "audio_technology": raw.get("audio_technology"),
        "price": price,
        "currency": _currency(raw.get("currency")),
        "reported_price": reported_price,
        "price_error": price_error,
        "audio_languages": _languages(raw.get("audio_languages")),
        "subtitle_languages": _languages(raw.get("subtitle_languages")),
        "deeplink": raw.get("deeplink"),
        "source_url": raw.get("source_url"),
        "available_from": raw.get("available_from"),
        "available_until": raw.get("available_until"),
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
    return offer_variant_key(dict(offer))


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
    requested = [str(code).strip().upper() for code in requested_markets]
    requested = list(dict.fromkeys(code for code in requested if code))
    unsupported = {str(code).strip().upper() for code in (unsupported_markets or [])}
    statuses = {str(code).strip().upper(): status for code, status in market_statuses.items()}
    unknown = set(statuses.values()) - MARKET_STATUSES
    if unknown:
        raise ValueError("unknown market status: " + ", ".join(sorted(map(str, unknown))))
    for country in unsupported:
        if statuses.get(country) in ("success_with_offers", "success_empty"):
            raise ValueError(f"{country} is unsupported but marked successful")
    unsupported.update(
        country for country, status in statuses.items() if status == "unsupported_market"
    )

    records = dedupe_offers(offers)
    raw_by_country = {}
    for record in records:
        raw_by_country.setdefault(record.get("country"), []).append(record)

    # Both successful statuses must agree with source-reported offer records.
    for country, status in statuses.items():
        if status == "success_empty" and raw_by_country.get(country):
            raise ValueError(f"{country} is success_empty but carries offers")
        if (
            status == "success_with_offers"
            and country in requested
            and not raw_by_country.get(country)
        ):
            raise ValueError(f"{country} is success_with_offers but has no offers")

    scope = {
        country for country in requested
        if statuses.get(country) == "success_with_offers" and country not in unsupported
    }
    excluded = [record for record in records if record.get("country") not in scope]
    records = [record for record in records if record.get("country") in scope]
    result_errors = list(errors or [])
    for country in sorted({record.get("country") for record in excluded}):
        result_errors.append(
            {
                "code": "offers_excluded_from_coverage",
                "country": country,
                "count": sum(1 for record in excluded if record.get("country") == country),
                "reason": "market was failed, unsupported, not checked, or not requested",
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
                    if status in ("success_with_offers", "success_empty")
                    else None
                ),
            }
        )

    completed = [
        row["country"] for row in markets
        if row["status"] in ("success_with_offers", "success_empty")
    ]
    with_offers = sorted({record.get("country") for record in records if record.get("country")})
    no_offers = [row["country"] for row in markets if row["status"] == "success_empty"]
    failed = [row["country"] for row in markets if row["status"] in ("failed", "partial", "title_not_found")]
    not_checked = [
        row["country"] for row in markets
        if row["status"] in ("not_checked", "unsupported_market")
    ]
    complete = (
        bool(requested)
        and len(completed) == len(requested)
        and not failed
        and not not_checked
        and not unsupported
    )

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
        "identity": dict(identity),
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
