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
OFFER_TYPES = frozenset(
    {"subscription", "free", "free_with_ads", "rent", "buy", "addon", "unknown"}
)
QUALITIES = frozenset({"4k", "hdr", "qhd", "hd", "sd"})

_MONETIZATION = {
    "FLATRATE": "subscription",
    "SUBSCRIPTION": "subscription",
    "ADS": "free_with_ads",
    "AD_SUPPORTED": "free_with_ads",
    "FREE_ADS": "free_with_ads",
    "FREE_WITH_ADS": "free_with_ads",
    "AVOD": "free_with_ads",
    "FREE": "free",
    "RENT": "rent",
    "BUY": "buy",
    "ADDON": "addon",
    "ADD_ON": "addon",
}
_QUALITY = {
    "4K": "4k",
    "UHD": "4k",
    "HDR": "hdr",
    "QHD": "qhd",
    "HD": "hd",
    "SD": "sd",
}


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
    normalized = _MONETIZATION.get(str(value or "").strip().upper(), "unknown")
    return normalized if normalized in OFFER_TYPES else "unknown"


def normalize_quality(value: Any) -> str | None:
    if value is None:
        return None
    normalized = _QUALITY.get(str(value).strip().upper()) or str(value).strip().lower()
    return normalized if normalized in QUALITIES else None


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


def _variant_key(offer: Mapping[str, Any]):
    """Collapse exact duplicates only; distinct variants stay distinct."""
    return (
        offer.get("country"),
        offer.get("source_offer_id"),
        offer.get("provider"),
        offer.get("package_id"),
        offer.get("monetization_type"),
        offer.get("presentation_type"),
        offer.get("price"),
        offer.get("currency"),
        offer.get("quality"),
        offer.get("deeplink"),
    )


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

    records = dedupe_offers(offers)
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
        len(completed) == len(requested)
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
            "unsupported_markets": sorted(unsupported | {m for m in requested if m in unsupported}),
            "not_checked_markets": not_checked,
            "complete": complete,
            "total_offers": len(records),
        },
        "markets": markets,
        "offers": records,
        "errors": list(errors or []),
    }
