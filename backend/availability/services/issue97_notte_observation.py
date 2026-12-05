"""Project a captured #97 response without opening a network client."""

import re

from django.utils import timezone

from availability.domain.enums import OfferType
from availability.domain.models import offer_variant_key
from availability.services.experiment_runner import ExperimentBlocked, validate_search_payload
from availability.services.issue97_collection import match_cohort_title
from availability.services.issue97_stage_d_observation import _check_market
from availability.services.issue97_stage_d_policy import sha256
from availability.services.normalize import (
    normalize_justwatch_offer_type, normalize_price, parse_availability_timestamp,
)
from availability.services.offer_variant_projection import public_offer_variant
from availability.sources.justwatch import JustWatchSource, justwatch_offer_variant
from availability.sources.justwatch_client import GRAPHQL_URL, SEASONS_QUERY, JustWatchClient, JustWatchError
from availability.sources.justwatch_providers import is_addon_package, provider_slug_for_package


def _token(value):
    if type(value) is int:
        value = str(value)
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_+.:= -]{1,128}", value):
        return value
    return None


def _window_end(value):
    try:
        end = parse_availability_timestamp(value)
    except ValueError:
        return {"available_until": None, "end_status": "invalid"}
    return {"available_until": end.isoformat() if end else None,
            "end_status": "reported" if end else "unreported"}


def _offers(scope, nodes, observed_at):
    rows = {}
    for node in nodes:
        for offer in node.offers:
            provider = provider_slug_for_package(offer.package)
            offer_class = normalize_justwatch_offer_type(offer.monetization_type)
            if offer_class == OfferType.SUBSCRIPTION and is_addon_package(offer.package):
                offer_class = OfferType.ADDON
            price = normalize_price(offer.retail_price_value, offer.currency, offer.retail_price)
            variant = justwatch_offer_variant(offer, price)
            key = (node.id, offer_variant_key(variant))
            rows[key] = {
                **public_offer_variant(variant, provider=provider, country=scope["country"], offer_class=offer_class),
                "season_number": node.season_number,
                "native_node_id": _token(node.id),
                "source_offer_id": _token(variant["source_offer_id"]),
                "variant_sha256": sha256(key[1].encode()),
                "package_id": _token(variant["package_id"]),
                "package": _token(variant["package"]),
                "monetization": _token(variant["monetization_type"]),
                "presentation": _token(variant["presentation_type"]),
                "offer_variant_type": _token(variant["type"]),
                "price_validation_error": price.error,
                "audio_languages": [item for value in offer.audio_languages if (item := _token(value))],
                "subtitle_languages": [item for value in offer.subtitle_languages if (item := _token(value))],
                "available_from": None,
                **_window_end(variant["available_to"]),
                "observed_at": observed_at.isoformat(),
                "mapping_status": "mapped" if provider and offer_class != OfferType.UNKNOWN else "unresolved",
            }
    return list(rows.values())


def _check_node(country, node):
    content = node["content"]
    _check_market(country, node, content)
    path = content.get("fullPath")
    if path and (not isinstance(path, str) or not path.startswith(f"/{country.lower()}/")):
        raise ExperimentBlocked("response title path differs from the reviewed market")
    offers = node.get("offers")
    if not isinstance(offers, list):
        raise ExperimentBlocked("response is missing the reviewed offers list")
    for offer in offers:
        _check_market(country, offer)
        for field in ("audioLanguages", "subtitleLanguages"):
            if offer.get(field) is not None and not isinstance(offer[field], list):
                raise ExperimentBlocked("response languages have an unexpected format")


def project_capture(scope, request_payload, response, *, observed_at, parent_node_id=None):
    """Project a single captured search or explicitly bound season response.

    Callers retain the original response and attempt record under restricted
    custody and supply its original observation time. No eligibility or
    positive plan decision follows from a projection.
    """
    if not timezone.is_aware(observed_at) or response.status_code != 200:
        raise ExperimentBlocked("capture requires HTTP 200 and an original timestamp with timezone")
    if parent_node_id and scope["media_type"] != "series":
        raise ExperimentBlocked("a season capture requires the reviewed series scope")
    country = scope["country"]

    def recorded_post(url, *, json, headers, timeout):
        if url != GRAPHQL_URL or json != request_payload:
            raise ExperimentBlocked("captured request differs from the frozen client payload")
        if parent_node_id:
            if (json["query"] != SEASONS_QUERY or json["variables"]["country"] != country
                    or json["variables"]["nodeId"] != parent_node_id):
                raise ExperimentBlocked("capture client requested a different season scope")
        else:
            validate_search_payload(scope, json)
        return response

    client = JustWatchClient(http_post=recorded_post, retries=1)
    try:
        envelope = response.json()
        data = envelope["data"]
        _check_market(country, envelope, data)
        if parent_node_id:
            parent = data["node"]
            _check_market(country, parent)
            if ("id" in parent and parent["id"] != parent_node_id) or not isinstance(parent["seasons"], list):
                raise ExperimentBlocked("season response differs from the reviewed parent")
            for season in parent["seasons"]:
                _check_node(country, season)
            nodes = list(JustWatchSource._season_matches(client.seasons(parent_node_id, country=country)))
            if any(node is None for node in nodes):
                raise ExperimentBlocked("season response has unresolved season identities")
        else:
            listing = data["popularTitles"]
            _check_market(country, listing)
            if not isinstance(listing["edges"], list):
                raise ExperimentBlocked("response search edges have an unexpected format")
            page = client.search_titles(
                scope["title"], country=country,
                object_types=["MOVIE" if scope["media_type"] == "movie" else "SHOW"],
            )
            match = match_cohort_title(scope, page.titles)
            nodes = [match] if match else []
            for edge in listing["edges"]:
                if match and edge["node"].get("id") == match.id:
                    _check_node(country, edge["node"])
        offers = _offers(scope, nodes, observed_at)
        response_sha256 = sha256(response.content)
    except (JustWatchError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ExperimentBlocked("capture does not match the reviewed response contract") from exc

    return {
        "scope_id": scope["scope_id"], "tmdb_id": scope["tmdb_id"], "media_type": scope["media_type"],
        "country": country, "source": "justwatch", "claim": "source_reported", "authoritative": False,
        "operation": "GetTitleNode" if parent_node_id else "GetSearchTitles",
        "native_title_id": _token(parent_node_id or (nodes[0].id if nodes else None)),
        "observed_at": observed_at.isoformat(), "response_sha256": response_sha256,
        "identity_matched": bool(parent_node_id or nodes),
        "status": "observed" if any(row["mapping_status"] == "mapped" for row in offers) else "unknown",
        "variants": offers,
    }
