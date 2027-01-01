"""Adapter for the existing Streaming Availability API client.

Reference implementation of the :class:`AvailabilitySource` interface: the
adapter retrieves provider-specific data (one TMDb-targeted API call across
all countries), maps it through the shared ``normalize`` helpers into
canonical :class:`ProviderOffer` values, and returns a
:class:`SourceFetchResult`. It never writes rows and never claims
authoritativeness.

Scope hints (``provider``/``country``) and ``cursor`` are accepted for
interface compatibility but ignored: this endpoint returns every country's
options for one title in a single request, with no pagination.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import replace

from tracker.services.preferences import selected_countries
from tracker.services.streaming_api import StreamingAvailabilityClient, resolve_season_number

from ..domain.enums import ContentType, OfferType, SourceType, SyncMode
from ..domain.models import DiscoveredContent, ProviderOffer
from ..services.normalize import (
    normalize_content_type, normalize_country, normalize_languages, normalize_offer_type,
    normalize_price,
)
from .base import ContentRequest, SourceCapabilities, SourceFetchResult


#: Offers that need their own payment. Several can share one offer row (a
#: price per quality, or two channels), so each is also kept as a variant.
SEPARATELY_PAID = frozenset({OfferType.ADDON, OfferType.RENT, OfferType.BUY})


def _shared_expiry(offers: list[ProviderOffer]) -> list[ProviderOffer]:
    """Give options of one stored offer one end date.

    The offer ends with its last option. If any option has no known end, the
    offer has none: a partly known end must not announce a departure.
    """
    ends = defaultdict(list)

    def key(offer):
        return offer.provider_id, offer.country, offer.provider_content_id, offer.offer_type

    for offer in offers:
        ends[key(offer)].append(offer.available_until)
    return [
        replace(offer, available_until=None if None in ends[key(offer)] else max(ends[key(offer)]))
        for offer in offers
    ]


class StreamingAvailabilitySource:
    slug = "streaming_availability"
    name = "Streaming Availability API"
    source_type = SourceType.API
    capabilities = SourceCapabilities(
        # Title-targeted: movie/series plus the season offers a series exposes.
        supported_content_types=frozenset(
            {ContentType.MOVIE, ContentType.SERIES, ContentType.SEASON}
        ),
        supports_incremental_sync=False,
        supports_title_fetch=True,
        supports_catalogue_sync=False,
        # ``authoritative`` must mean: these offers are the COMPLETE snapshot of
        # the provider+country scope a SyncRun covers, so unseen offers there may
        # be deactivated. A title-targeted endpoint returning an unknown
        # subset of each catalogue can never claim that, so
        # this source is permanently non-authoritative.
        supports_authoritative_snapshots=False,
        supports_tmdb_ids=True,
        supports_seasons=True,
        supports_episodes=False,
        supports_languages=True,
    )

    def __init__(self, client=None):
        self.client = client or StreamingAvailabilityClient()

    def fetch(self, content=None, *, provider=None, country=None, cursor=None) -> SourceFetchResult:
        if content is None:
            raise ValueError(
                "streaming_availability is title-targeted: a content request is required"
            )
        request = content if isinstance(content, ContentRequest) else ContentRequest.from_content(content)
        result = self.client.get_availability(request.tmdb_id, content_type=request.content_type)
        content_type = normalize_content_type(request.content_type)
        offers: list[ProviderOffer] = []
        contents: list[DiscoveredContent] = []
        # One answer lists rentals in some sixty countries. Only those in a
        # country somebody selected are of use.
        rental_countries = selected_countries()

        def wanted(offer):
            return (normalize_offer_type(offer.offer_type) not in (OfferType.RENT, OfferType.BUY)
                    or normalize_country(offer.country) in rental_countries)

        for offer in filter(wanted, result.offers):
            offers.append(self._offer(offer, result.tmdb_id, content_type))
            contents.append(self._content(offers[-1].provider_id, str(result.tmdb_id), content_type, request))
        if content_type == ContentType.SERIES:
            for season in result.seasons or []:
                number = resolve_season_number(season, request.seasons_data)
                if number is None:
                    continue
                for offer in filter(wanted, season.offers or []):
                    content_id = f"{result.tmdb_id}:season:{number}"
                    offers.append(self._offer(offer, result.tmdb_id, ContentType.SEASON, number, content_id))
                    contents.append(self._content(
                        offers[-1].provider_id, content_id, ContentType.SEASON, request, number,
                        parent_tmdb_id=result.tmdb_id,
                    ))
        return SourceFetchResult(contents=contents, offers=_shared_expiry(offers), sync_mode=SyncMode.TARGETED)

    @staticmethod
    def _content(provider_id, provider_content_id, content_type, request, season_number=None,
                 *, parent_tmdb_id=None):
        return DiscoveredContent(provider_id=str(provider_id).lower(), provider_content_id=provider_content_id,
            content_type=content_type, title=request.title, season_number=season_number,
            external_ids={"tmdb": str(request.tmdb_id)}, source_id=StreamingAvailabilitySource.slug,
            parent_tmdb_id=parent_tmdb_id)

    @staticmethod
    def _offer(offer, tmdb_id, content_type, season_number=None, provider_content_id=None):
        provider_content_id = provider_content_id or str(tmdb_id)
        country = normalize_country(offer.country)
        provider_id = str(offer.service_id).strip().lower()
        offer_type = normalize_offer_type(offer.offer_type)
        if provider_id == "apple" and offer_type in (OfferType.RENT, OfferType.BUY):
            # This source uses one id for Apple TV+ and Apple's separate store.
            provider_id = "apple_tv_store"
        price = normalize_price(offer.price_amount, offer.price_currency)
        quality = (offer.quality or "").lower()
        audio = normalize_languages(offer.audio_languages)
        subtitles = normalize_languages(offer.subtitle_languages)
        variant = None
        if offer_type in SEPARATELY_PAID:
            variant = {
                "addon_id": offer.addon_id, "addon_name": offer.addon_name,
                "presentation_type": quality, "url": offer.link or "",
                "amount": None if price.amount is None else str(price.amount),
                "currency": price.currency, "validation_error": price.error,
                "available_to": offer.expires_on.isoformat() if offer.expires_on else None,
                "audio_languages": audio, "subtitle_languages": subtitles,
            }
        return ProviderOffer(
            provider_id=provider_id, provider_content_id=provider_content_id, country=country,
            content_type=content_type, tmdb_id=tmdb_id, season_number=season_number,
            episode_number=None, offer_type=offer_type,
            provider_url=offer.link or "", quality=quality,
            audio_languages=audio,
            subtitle_languages=subtitles,
            available_until=offer.expires_on,
            source_record_id=f"{provider_id}:{country}:{content_type}:{season_number if season_number is not None else ''}:{offer.offer_type}",
            source_version="v4",
            price_amount=price.amount, price_currency=price.currency, price_error=price.error,
            source_variant=variant,
        )
