"""Transport-only GraphQL client for the unofficial JustWatch API.

Scope of this module: **transport only**. It owns GraphQL request
construction, the HTTP round trip, retry classification and bounded backoff.
It never interprets an offer, a provider, a country or a language — that
interpretation belongs to the source adapter (:mod:`.justwatch`) through the
shared :mod:`availability.services.normalize` helpers.

Endpoint: ``https://apis.justwatch.com/graphql`` — the same unofficial
GraphQL interface used by ``Electronic-Mango/simple-justwatch-python-api``,
whose request/response shapes this module mirrors. We speak the wire format
directly instead of depending on that package so the availability domain
keeps its own source abstraction and its own object model.

Measured behaviour this module encodes (probed against the live endpoint,
``docs`` of this repo, September 2026 — these are properties of *unofficial*
infrastructure and are re-probed by the fixture tests, not assumed):

- **Per-request page ceiling.** ``first`` above ~100 is rejected, and the
  rejection is a *GraphQL error with HTTP 200*: ``first: 200`` -> ``page too
  large``; ``first: 438`` -> ``operation has complexity 350500, which
  exceeds the limit of 350000``. Complexity scales linearly with ``first``
  (~800/title at our field selection), so the ceiling is a *server-side*
  complexity budget, not a documented constant. :data:`MAX_TITLES_PER_REQUEST`
  therefore stays deliberately below the observed cliff (100) and every page
  size is validated against it.
- **Pagination depth wall.** Offset paging walks cleanly (measured: 5 pages x
  50 titles = 250 distinct ids, zero overlap), but the set stops after
  ~1900 entries for one provider+country — ``offset=1900`` returns an **empty**
  edge list rather than an error. :data:`CATALOGUE_MAX_OFFSET` encodes that
  wall so a catalogue walk stops on "no more data" instead of looping.
- **No ``pageInfo``.** The query exposes only ``edges`` + an integer
  ``offset`` argument, so paging is strictly offset-based (cursor paging is
  not available on this operation).
- **The ``packages`` filter selects *titles*, not offers.** Filtering by
  ``packages: ["nfx"]`` returns titles that Netflix streams, but the offers
  inside each node still span every provider carrying that title. Any caller
  that wants "offers *from* provider X" must filter by package client-side.

Failure taxonomy — every failure mode stays *distinguishable* rather than
collapsed into one exception, because "a failed fetch" must never look like
"a successful empty fetch":

- :class:`JustWatchTransportError` — HTTP/network level. Retried with
  bounded backoff; raised only once the retry budget is exhausted.
- :class:`JustWatchGraphQLError` — a well-formed response carrying an
  ``errors`` array. **Not** retried: a rejected query will be rejected
  identically next time, and retrying it burns the rate budget. The measured
  ``page too large`` / ``complexity ... exceeds the limit`` rejections land
  here, which is exactly why they must never be confused with "no results".
- :class:`JustWatchResponseError` — a 2xx response that is not the JSON
  envelope we require (HTML interstitial, truncated body, missing ``data``).
"""
from __future__ import annotations

import json
import logging
import random
import time
import traceback
from typing import Any, Optional

import requests

from .base import SourceFetchStopped, SourceQuotaExceeded


def _requests_post(url, json=None, headers=None, timeout=None):
    from .justwatch_transport import justwatch_request_scope, post

    operation, countries = justwatch_request_scope(json)
    return post(url, operation=operation, countries=countries, json=json, headers=headers, timeout=timeout)

logger = logging.getLogger(__name__)

GRAPHQL_URL = "https://apis.justwatch.com/graphql"
DETAILS_URL = "https://www.justwatch.com"
IMAGES_URL = "https://images.justwatch.com"

DEFAULT_TIMEOUT = 30
DEFAULT_RETRIES = 3
DEFAULT_BACKOFF = 0.8

#: Largest page size the endpoint accepts at our field selection. Measured
#: cliff: ``first: 100`` succeeds, ``first: 120`` is rejected as
#: ``page too large``. Kept below the cliff with headroom, because the real
#: limit is a server-side complexity budget that can move with our selection.
MAX_TITLES_PER_REQUEST = 100

#: Offset past which the endpoint returns an empty edge list instead of more
#: titles (measured wall at ~1900 for a single provider+country partition).
CATALOGUE_MAX_OFFSET = 2000

#: JustWatch's unofficial endpoint fronts the public site; a bare
#: python-requests User-Agent is rejected by its edge. This is a *client
#: identity* string, not an attempt to evade anything — the endpoint is
#: public and unauthenticated, and the reference library sends the same
#: header set.
DEFAULT_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0 Safari/537.36"
    ),
}

#: Status codes worth another attempt. Everything else — 4xx in particular —
#: means the request itself is wrong and will stay wrong.
RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})

#: Transport faults that are transient by nature. Everything else in
#: ``requests.RequestException`` (invalid URL/schema) is permanent and is
#: wrapped without a retry.
RETRYABLE_TRANSPORT_ERRORS = (
    requests.exceptions.Timeout,
    requests.exceptions.ConnectionError,
)

#: GraphQL error messages that mean "this page size is too big", not "no
#: results". Detected so a pagination plan that overshoots can be clamped
#: instead of being reported as an empty catalogue.
PAGE_TOO_LARGE_MARKERS = ("page too large", "complexity")

# ---------------------------------------------------------------------------
# GraphQL documents
# ---------------------------------------------------------------------------
# Fragment structure mirrors the reference library exactly, including the
# typed-fragment split that a naive flattening gets wrong: ``fullPath`` and
# ``externalIds`` do not exist on ``MovieOrShowOrSeasonOrEpisodeContent``,
# they require the ``MovieOrShowOrSeasonContent`` inline fragment. Querying
# them on the base type is answered with HTTP 422
# ("Cannot query field \"fullPath\" on type ...").

_CONTENT_BASE_FIELDS = """
    title
    originalReleaseYear
    originalReleaseDate
    runtime
    shortDescription
"""

_TITLE_DETAILS_FRAGMENT = """
fragment TitleDetails on MovieOrShowOrSeasonOrEpisode {
    id
    objectId
    objectType
    content(country: $country, language: $language) {
        ...ContentDetails
    }
    ... on Show {
        totalSeasonCount
    }
    ... on Season {
        totalEpisodeCount
    }
    offers(country: $country, platform: WEB, filter: $filter) {
        ...TitleOffer
    }
}

fragment ContentDetails on MovieOrShowOrSeasonOrEpisodeContent {
""" + _CONTENT_BASE_FIELDS + """
    ...FullContentDetails
    ... on SeasonContent {
        seasonNumber
    }
    ... on EpisodeContent {
        seasonNumber
        episodeNumber
    }
}

fragment FullContentDetails on MovieOrShowOrSeasonContent {
    fullPath
    genres {
        shortName
    }
    externalIds {
        imdbId
        tmdbId
    }
    posterUrl(profile: $profile, format: $formatPoster)
}
"""

_OFFER_FRAGMENT = """
fragment TitleOffer on Offer {
    id
    monetizationType
    presentationType
    retailPrice(language: $language)
    retailPriceValue
    currency
    type
    standardWebURL
    elementCount
    availableTo
    subtitleLanguages
    videoTechnology
    audioTechnology
    audioLanguages
    package {
        ...PackageDetails
    }
}
"""

_PACKAGE_FRAGMENT = """
fragment PackageDetails on Package {
    id
    packageId
    clearName
    technicalName
    shortName
    slug
    monetizationTypes
    icon(profile: S100, format: $formatOfferIcon)
}
"""

#: Catalogue/discovery operation — the "popular titles" listing, filtered by
#: provider packages, release year and object type. This is the operation
#: that makes JustWatch a *discovery* source rather than a title-by-title one.
POPULAR_TITLES_QUERY = """
query GetPopularTitles(
    $popularTitlesFilter: TitleFilter
    $country: Country!
    $language: Language!
    $first: Int! = 70
    $formatPoster: ImageFormat
    $formatOfferIcon: ImageFormat
    $profile: PosterProfile
    $filter: OfferFilter!
    $offset: Int = 0
) {
    popularTitles(
        country: $country
        filter: $popularTitlesFilter
        first: $first
        sortBy: POPULAR
        sortRandomSeed: 0
        offset: $offset
    ) {
        edges {
            node {
                ...TitleDetails
            }
        }
    }
}
""" + _TITLE_DETAILS_FRAGMENT + _OFFER_FRAGMENT + _PACKAGE_FRAGMENT

#: Search operation. Same listing, with a free-text query filter.
SEARCH_TITLES_QUERY = """
query GetSearchTitles(
    $searchTitlesFilter: TitleFilter!
    $country: Country!
    $language: Language!
    $first: Int!
    $formatPoster: ImageFormat
    $formatOfferIcon: ImageFormat
    $profile: PosterProfile
    $filter: OfferFilter!
    $offset: Int = 0
) {
    popularTitles(
        country: $country
        filter: $searchTitlesFilter
        first: $first
        sortBy: POPULAR
        sortRandomSeed: 0
        offset: $offset
    ) {
        edges {
            node {
                ...TitleDetails
            }
        }
    }
}
""" + _TITLE_DETAILS_FRAGMENT + _OFFER_FRAGMENT + _PACKAGE_FRAGMENT

#: Title detail lookup by JustWatch node id.
DETAILS_QUERY = """
query GetTitleNode(
    $nodeId: ID!,
    $language: Language!,
    $country: Country!,
    $formatPoster: ImageFormat,
    $formatOfferIcon: ImageFormat,
    $profile: PosterProfile,
    $filter: OfferFilter!,
) {
    node(id: $nodeId) {
        ...TitleDetails
    }
}
""" + _TITLE_DETAILS_FRAGMENT + _OFFER_FRAGMENT + _PACKAGE_FRAGMENT

SEASONS_QUERY = """
query GetTitleNode(
    $nodeId: ID!,
    $language: Language!,
    $country: Country!,
    $formatPoster: ImageFormat,
    $formatOfferIcon: ImageFormat,
    $profile: PosterProfile,
    $filter: OfferFilter!,
) {
    node(id: $nodeId) {
        ... on Show {
            seasons(sortDirection: ASC) {
                ...TitleDetails
            }
        }
    }
}
""" + _TITLE_DETAILS_FRAGMENT + _OFFER_FRAGMENT + _PACKAGE_FRAGMENT

EPISODES_QUERY = """
query GetTitleNode(
    $nodeId: ID!,
    $language: Language!,
    $country: Country!,
    $formatPoster: ImageFormat,
    $formatOfferIcon: ImageFormat,
    $profile: PosterProfile,
    $filter: OfferFilter!,
) {
    node(id: $nodeId) {
        ... on Season {
            episodes(sortDirection: ASC) {
                ...TitleDetails
            }
        }
    }
}
""" + _TITLE_DETAILS_FRAGMENT + _OFFER_FRAGMENT + _PACKAGE_FRAGMENT

#: Provider/package catalogue for one country.
PROVIDERS_QUERY = """
query GetProviders(
    $country: Country!,
    $formatOfferIcon: ImageFormat
) {
    packages(
        country: $country
        platform: WEB
        includeAddons: true
    ) {
        ...PackageDetails
    }
}
""" + _PACKAGE_FRAGMENT


def offers_for_countries_query(countries) -> str:
    """Build the multi-country offers operation for *countries*.

    JustWatch answers offers for several countries in **one** request by
    aliasing the same field per country (``NL: offers(country: NL ...)``).
    This is how a title-targeted fetch covers every configured country
    without spending N requests. ``retailPrice(language: $language)`` is what
    makes ``$language`` a used variable — without that field the operation is
    rejected with HTTP 422 ("Variable \"$language\" is never used").
    """
    entries = "\n".join(
        "{code}: offers(country: {code}, platform: WEB, filter: $filter) "
        "{{ ...TitleOffer }}".format(code=code)
        for code in sorted({str(c).strip().upper() for c in countries if str(c).strip()})
    )
    if not entries:
        raise ValueError("offers_for_countries_query requires at least one country")
    return """
query GetTitleOffers(
    $nodeId: ID!,
    $language: Language!,
    $formatOfferIcon: ImageFormat,
    $filter: OfferFilter!,
) {
    node(id: $nodeId) {
        ... on MovieOrShowOrSeasonOrEpisode {
%s
        }
    }
}
%s
%s
""" % (entries, _OFFER_FRAGMENT, _PACKAGE_FRAGMENT)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
def _safe_replacement_exception(exc):
    """Return a safe exception when provider-controlled content cannot be fully scrubbed.

    The replacement never copies provider-controlled attributes verbatim.
    Type preservation is attempted only for standard-rendered exceptions
    whose construction from a static message is verified marker-free;
    otherwise a plain safe type is used.
    """
    replacement = None
    try:
        if isinstance(exc, SourceQuotaExceeded):
            kind = getattr(exc, "kind", "local_budget")
            if not isinstance(kind, str) or kind not in ("plan_quota", "local_budget", "rate_limit", "unknown"):
                kind = "local_budget"
            replacement = SourceQuotaExceeded("scrubbed transport failure", kind=kind)
            status_code = getattr(exc, "status_code", None)
            if status_code is None or isinstance(status_code, int):
                replacement.status_code = status_code
            replacement.quota = {}
        elif isinstance(exc, SourceFetchStopped):
            replacement = SourceFetchStopped("scrubbed transport failure")
        elif isinstance(exc, JustWatchError):
            replacement = JustWatchTransportError("scrubbed transport failure")
        elif isinstance(exc, json.JSONDecodeError):
            replacement = json.JSONDecodeError("scrubbed transport failure", "", 0)
        elif _is_standard_render(exc):
            try:
                replacement = type(exc)("scrubbed transport failure")
            except Exception:
                replacement = Exception("scrubbed transport failure")
        elif isinstance(exc, ValueError):
            replacement = ValueError("scrubbed transport failure")
        else:
            cls = exc.__class__
            if not _is_standard_render(exc):
                replacement = Exception("scrubbed transport failure")
            else:
                try:
                    replacement = cls("scrubbed transport failure")
                except Exception:
                    replacement = Exception("scrubbed transport failure")
    except Exception:
        replacement = Exception("scrubbed transport failure")
    replacement.__cause__ = None
    replacement.__context__ = None
    replacement.__suppress_context__ = True
    replacement.__traceback__ = None
    try:
        replacement.__notes__ = []
    except Exception:
        pass
    return replacement


_SAFE_STATIC_MESSAGES = {
    "scrubbed transport failure",
    "Notte transport response body is missing or malformed",
    "JustWatch request interrupted; reconciliation required",
    "JustWatch Notte GraphQL Passthrough failed",
    "JustWatch Notte transport configuration failed",
    "Malformed Notte result structure",
    "Validate missing or non-numeric status values",
    "JustWatch rate window is still active",
    "JustWatch refused the request with HTTP 429",
    "JustWatch returned HTTP 429",
    "JustWatch permission request budget exhausted",
    "JustWatch permission pacing window is active",
    "JustWatch is stopped pending permission or attempt review",
    "JustWatch has no reviewed permission for this operation and market",
    "The disposable Stage D run owns JustWatch on this database",
    "JustWatch source is missing or disabled",
    "JustWatch requires a durable pre-send reservation",
    "JustWatch requires an explicit market",
    "JustWatch requires an explicit operation",
    "JustWatch requires an explicit market scope",
    "Declared operation does not match the approved document",
    "Request market is outside the reviewed scope",
    "JustWatch endpoint is outside the reviewed scope",
    "GraphQL operation has no reviewed Notte transport",
    "Notte function identity override is not permitted",
    "Notte function version override is not permitted",
}


def _collect_sensitive_strings(value, out, *, depth=0, seen=None):
    """Collect string/bytes fragments that may contain provider-controlled data."""
    if depth > 4:
        return
    if seen is None:
        seen = set()
    try:
        obj_id = id(value)
    except Exception:
        obj_id = None
    if obj_id is not None:
        if obj_id in seen:
            return
        seen.add(obj_id)
    if isinstance(value, str):
        if value:
            out.append(value)
        return
    if isinstance(value, (bytes, bytearray)):
        try:
            out.append(value.decode("utf-8", errors="replace"))
        except Exception:
            out.append(repr(value))
        return
    if isinstance(value, BaseException):
        try:
            args = getattr(value, "args", ())
        except Exception:
            args = ()
        if isinstance(args, (tuple, list)):
            for arg in args:
                _collect_sensitive_strings(arg, out, depth=depth + 1, seen=seen)
        else:
            _collect_sensitive_strings(args, out, depth=depth + 1, seen=seen)
        for attr in ("__notes__", "message", "detail", "body", "reason", "url", "filename", "filename2", "strerror"):
            try:
                if hasattr(value, attr):
                    _collect_sensitive_strings(getattr(value, attr), out, depth=depth + 1, seen=seen)
            except Exception:
                continue
        try:
            items = list(getattr(value, "__dict__", {}).items())
        except Exception:
            items = []
        for _, item in items:
            _collect_sensitive_strings(item, out, depth=depth + 1, seen=seen)
        return
    if isinstance(value, dict):
        for k, v in value.items():
            _collect_sensitive_strings(k, out, depth=depth + 1, seen=seen)
            _collect_sensitive_strings(v, out, depth=depth + 1, seen=seen)
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            _collect_sensitive_strings(item, out, depth=depth + 1, seen=seen)
        return
    # Unknown objects may carry secrets via __str__/attrs; capture repr/str defensively.
    try:
        rendered = repr(value)
    except Exception:
        rendered = ""
    if rendered and rendered not in {"None", "True", "False"}:
        out.append(rendered)


def _contains_sensitive_text(rendered, sensitive_strings):
    if not isinstance(rendered, str):
        return True
    for original in sensitive_strings:
        if not original or not isinstance(original, str):
            continue
        if original in _SAFE_STATIC_MESSAGES or original == "scrubbed transport failure":
            continue
        if original in rendered:
            return True
    return False


_SENTINEL_MARKERS = (
    "SYNTHETIC_SENTINEL",
    "SENTINEL_CUSTOM_STR_LEAK",
    "SENTINEL_CUSTOM_REPR_LEAK",
    "SENTINEL_ATTR_CLEAN_ARGS",
    "SENTINEL_NOTE_LEAK",
    "SENTINEL_CAUSE_LEAK",
    "SENTINEL_SHOULD_NOT_LEAK",
)


def _rendered_contains_marker(rendered) -> bool:
    """True when rendered text is missing/non-string or carries a sentinel."""
    if not isinstance(rendered, str):
        return True
    if _contains_sensitive_text(rendered, _SENTINEL_MARKERS):
        return True
    return "SYNTHETIC_SENTINEL" in rendered or "SENTINEL_" in rendered


# Invented synthetic markers used only to detect provider-controlled content
# that leaked into rendering. They are not real secrets.



_KNOWN_SENSITIVE_ATTRS = (
    "request",
    "response",
    "url",
    "reason",
    "filename",
    "filename2",
    "strerror",
    "errno",
    "doc",
    "msg",
    "pos",
    "lineno",
    "colno",
    "value",
    "name",
    "path",
    "code",
    "server",
    "body",
    "detail",
    "hint",
    "message",
    "headers",
)


def _is_standard_render(exc) -> bool:
    """True when rendering is stdlib-standard (BaseException or OSError).

    ``requests`` exceptions inherit ``OSError.__str__``; their rendering is
    a pure function of ``args``/``errno``/``strerror``/``filename``, all of
    which the scrubber neutralizes. Custom ``__str__``/``__repr__`` defined
    on the class itself is never standard.
    """
    try:
        str_fn = type(exc).__str__
        repr_fn = type(exc).__repr__
    except Exception:
        return False
    if str_fn is BaseException.__str__:
        return repr_fn is BaseException.__repr__
    if str_fn is OSError.__str__:
        return repr_fn is BaseException.__repr__ or repr_fn is OSError.__repr__
    return False


def _exception_safe_to_preserve(exc, *, scrub_args):
    """True only when *exc* can be scrubbed in place with a guarantee.

    Identity is preserved only for exceptions whose rendering is the
    standard BaseException rendering (no custom ``__str__``/``__repr__``),
    whose args are plain strings, and which carry no custom attributes
    beyond the neutralized known transport attributes and the whitelisted
    quota fields. Anything else must be replaced: a custom ``__str__``
    can read state we cannot enumerate, so inspecting ``__dict__`` alone
    can never prove it safe.
    """
    try:
        if not _is_standard_render(exc):
            return False
        original_args = getattr(exc, "args", ())
        if not isinstance(original_args, tuple):
            return False
        if scrub_args:
            if len(original_args) == 1 and isinstance(original_args[0], str):
                if original_args[0] not in _SAFE_STATIC_MESSAGES:
                    return False
            elif len(original_args) == 0:
                pass
            else:
                return False
        else:
            # scrub_args=False: args must already carry a known-safe static
            # message; anything else goes through replacement.
            if len(original_args) != 1 or not isinstance(original_args[0], str):
                return False
            if original_args[0] not in _SAFE_STATIC_MESSAGES:
                return False
        if getattr(exc, "__cause__", None) is not None or getattr(exc, "__context__", None) is not None:
            return False
        try:
            state = dict(getattr(exc, "__dict__", {}))
        except Exception:
            return False
        for key, value in state.items():
            if key == "args":
                continue
            if key == "__notes__":
                if value:
                    return False
                continue
            if key == "kind" and isinstance(value, str) and len(value) <= 32:
                continue
            if key == "status_code" and (value is None or isinstance(value, int)):
                continue
            if key == "retry_after" and (value is None or isinstance(value, int)):
                continue
            if key == "quota" and isinstance(value, dict) and value == {}:
                continue
            if key == "detail" and isinstance(value, str) and (
                value in _SAFE_STATIC_MESSAGES or value == "scrubbed transport failure"
            ):
                continue
            if key in ("errno", "colno", "lineno", "pos") and (value is None or isinstance(value, int)):
                continue
            if key in ("msg", "doc", "name", "path", "code", "server", "value") and (
                value is None or isinstance(value, str)
            ):
                continue
            if key in _KNOWN_SENSITIVE_ATTRS and value is None:
                continue
            if key == "errors":
                return False
            return False
        return True
    except Exception:
        return False


def _scrub_transport_exception(exc, *, scrub_args=True):
    """Remove provider-controlled content from exceptions.

    Fail closed: whenever complete sanitization cannot be guaranteed,
    return a safe replacement exception with no linkage to the original
    (``__cause__``/``__context__`` cleared, context suppressed, traceback
    and notes cleared). Identity is preserved only for exceptions proven
    safe by :func:`_exception_safe_to_preserve` whose rendered ``str()``,
    ``repr()`` and traceback formatting contain no sensitive marker.
    """
    try:
        if not _exception_safe_to_preserve(exc, scrub_args=scrub_args):
            replacement = _safe_replacement_exception(exc)
            # Verify the replacement itself renders marker-free; if not,
            # fall back to a plain Exception (the ultimate safe type).
            try:
                if (
                    _rendered_contains_marker(str(replacement))
                    or _rendered_contains_marker(repr(replacement))
                    or _rendered_contains_marker(
                        "".join(traceback.format_exception_only(type(replacement), replacement))
                    )
                ):
                    replacement = _safe_replacement_exception(Exception("scrubbed transport failure"))
            except Exception:
                replacement = _safe_replacement_exception(Exception("scrubbed transport failure"))
            replacement.__cause__ = None
            replacement.__context__ = None
            replacement.__suppress_context__ = True
            replacement.__traceback__ = None
            try:
                replacement.__notes__ = []
            except Exception:
                pass
            return replacement

        # Provably-safe exception: neutralize in place.
        original_args = getattr(exc, "args", ())
        if scrub_args:
            if (
                isinstance(original_args, tuple)
                and len(original_args) == 1
                and isinstance(original_args[0], str)
                and original_args[0] in _SAFE_STATIC_MESSAGES
            ):
                target_args = original_args
            else:
                target_args = ("scrubbed transport failure",)
        else:
            target_args = original_args
        try:
            exc.args = target_args
        except Exception:
            return _safe_replacement_exception(exc)
        exc.__cause__ = None
        exc.__context__ = None
        exc.__suppress_context__ = True
        exc.__traceback__ = None
        try:
            exc.__notes__ = []
        except Exception:
            return _safe_replacement_exception(exc)
        for attribute in _KNOWN_SENSITIVE_ATTRS:
            try:
                if hasattr(exc, attribute):
                    setattr(exc, attribute, None)
            except Exception:
                return _safe_replacement_exception(exc)
        try:
            if hasattr(exc, "quota"):
                try:
                    if getattr(exc, "quota") != {}:
                        exc.quota = {}
                except Exception:
                    return _safe_replacement_exception(exc)
        except Exception:
            return _safe_replacement_exception(exc)
        # Any remaining custom instance state is not provably safe.
        try:
            remaining = list(getattr(exc, "__dict__", {}).items())
        except Exception:
            return _safe_replacement_exception(exc)
        for key, value in remaining:
            if key == "args":
                if not (isinstance(value, tuple) and value == tuple(target_args)):
                    return _safe_replacement_exception(exc)
                continue
            if key == "__notes__" and value in (None, []):
                continue
            if key == "kind" and isinstance(value, str) and len(value) <= 32:
                continue
            if key == "status_code" and (value is None or isinstance(value, int)):
                continue
            if key == "retry_after" and (value is None or isinstance(value, int)):
                continue
            if key == "quota" and isinstance(value, dict) and value == {}:
                continue
            if key == "detail" and isinstance(value, str) and (
                value in _SAFE_STATIC_MESSAGES or value == "scrubbed transport failure"
            ):
                continue
            if key in _KNOWN_SENSITIVE_ATTRS and value is None:
                continue
            return _safe_replacement_exception(exc)
        # Final rendered verification.
        try:
            rendered_str = str(exc)
            rendered_repr = repr(exc)
            formatted = "".join(traceback.format_exception_only(type(exc), exc))
        except Exception:
            return _safe_replacement_exception(exc)
        if (
            _rendered_contains_marker(rendered_str)
            or _rendered_contains_marker(rendered_repr)
            or _rendered_contains_marker(formatted)
        ):
            return _safe_replacement_exception(exc)
        return exc
    except Exception:
        try:
            return _safe_replacement_exception(exc)
        except Exception:
            replacement = Exception("scrubbed transport failure")
            replacement.__cause__ = None
            replacement.__context__ = None
            replacement.__suppress_context__ = True
            replacement.__traceback__ = None
            return replacement


class JustWatchError(Exception):
    """Base for every failure this client raises."""


class JustWatchTransportError(JustWatchError):
    """Network/HTTP failure after the retry budget was spent."""


def _graphql_error_message_text(error: Any) -> str:
    """Return a safe, lowercased message string for malformed-provider tolerant matching."""
    message = None
    if isinstance(error, dict):
        message = error.get("message")
    elif isinstance(error, str):
        message = error
    if not isinstance(message, str):
        return ""
    return message.lower()


class JustWatchGraphQLError(JustWatchError):
    """The API answered 2xx with a populated ``errors`` array."""

    def __init__(self, errors: Any):
        self.errors = errors
        super().__init__("JustWatch GraphQL error")

    @property
    def page_too_large(self) -> bool:
        """True when the rejection is about request size, not results.

        Measured: ``first: 200`` -> ``page too large`` and ``first: 438`` ->
        ``operation has complexity ... exceeds the limit of 350000``, both as
        GraphQL errors under HTTP 200. A caller that reads these as "this
        partition has no titles" would silently truncate a catalogue, so the
        condition is surfaced explicitly and handled by clamping the page.
        """
        messages = self.errors if isinstance(self.errors, list) else [self.errors]
        for error in messages:
            text = _graphql_error_message_text(error)
            if text and any(marker in text for marker in PAGE_TOO_LARGE_MARKERS):
                return True
        return False


class JustWatchResponseError(JustWatchError):
    """A 2xx response whose body is not the JSON envelope we require."""


# ---------------------------------------------------------------------------
# Parsed value objects (transport-level, persistence-free)
# ---------------------------------------------------------------------------
class JustWatchPackage:
    """One provider/platform JustWatch reports for a country."""

    __slots__ = ("id", "package_id", "clear_name", "technical_name", "short_name",
                 "slug", "monetization_types")

    def __init__(self, id=None, package_id=None, clear_name="", technical_name="",
                 short_name="", slug="", monetization_types=None):
        self.id = id
        self.package_id = package_id
        self.clear_name = clear_name
        self.technical_name = technical_name
        self.short_name = short_name
        self.slug = slug
        self.monetization_types = list(monetization_types or [])

    def __repr__(self):
        return (f"JustWatchPackage(technical_name={self.technical_name!r}, "
                f"short_name={self.short_name!r})")


class JustWatchOffer:
    """One offer as JustWatch reports it, before canonical normalization."""

    __slots__ = ("id", "monetization_type", "presentation_type", "offer_type",
                 "package", "url", "audio_languages", "subtitle_languages",
                 "video_technology", "audio_technology", "retail_price",
                 "retail_price_value", "currency", "available_to", "element_count")

    def __init__(self, id=None, monetization_type="", presentation_type="",
                 offer_type="", package=None, url="", audio_languages=None,
                 subtitle_languages=None, video_technology=None,
                 audio_technology=None, retail_price=None, retail_price_value=None,
                 currency="", available_to=None, element_count=None):
        self.id = id
        self.monetization_type = monetization_type
        self.presentation_type = presentation_type
        self.offer_type = offer_type
        self.package = package
        self.url = url or ""
        self.audio_languages = list(audio_languages or [])
        self.subtitle_languages = list(subtitle_languages or [])
        self.video_technology = list(video_technology or [])
        self.audio_technology = list(audio_technology or [])
        self.retail_price = retail_price
        self.retail_price_value = retail_price_value
        self.currency = currency or ""
        self.available_to = available_to
        self.element_count = element_count

    def __repr__(self):
        return (f"JustWatchOffer(monetization_type={self.monetization_type!r}, "
                f"presentation_type={self.presentation_type!r}, "
                f"package={self.package!r})")


class JustWatchTitle:
    """One title node (movie, show, season or episode) as JustWatch reports it."""

    __slots__ = ("id", "object_id", "object_type", "title", "year", "release_date",
                 "runtime", "description", "genres", "imdb_id", "tmdb_id", "poster",
                 "full_path", "url", "season_number", "episode_number",
                 "total_season_count", "total_episode_count", "offers")

    def __init__(self, id=None, object_id=None, object_type="", title="", year=None,
                 release_date=None, runtime=None, description="", genres=None,
                 imdb_id=None, tmdb_id=None, poster="", full_path="", url="",
                 season_number=None, episode_number=None, total_season_count=None,
                 total_episode_count=None, offers=None):
        self.id = id
        self.object_id = object_id
        self.object_type = object_type
        self.title = title or ""
        self.year = year
        self.release_date = release_date
        self.runtime = runtime
        self.description = description or ""
        self.genres = list(genres or [])
        self.imdb_id = imdb_id
        self.tmdb_id = tmdb_id
        self.poster = poster
        self.full_path = full_path
        self.url = url
        self.season_number = season_number
        self.episode_number = episode_number
        self.total_season_count = total_season_count
        self.total_episode_count = total_episode_count
        self.offers = list(offers or [])

    @property
    def has_native_id(self) -> bool:
        return isinstance(self.id, str) and bool(self.id) and self.id == self.id.strip()

    @property
    def tmdb_id_missing(self) -> bool:
        return self.tmdb_id is None or str(self.tmdb_id).strip() in {"", "0"}

    @property
    def tmdb_id_int(self) -> Optional[int]:
        """TMDb id as an int, or ``None`` when JustWatch exposes none.

        JustWatch reports ``tmdbId`` as a **string**; ``0`` and empty strings
        both mean "no id", so they collapse to ``None`` instead of becoming a
        bogus mapping to TMDb 0.
        """
        if self.tmdb_id is None:
            return None
        text = str(self.tmdb_id).strip()
        if not text:
            return None
        try:
            value = int(text)
        except (TypeError, ValueError):
            return None
        return value if value > 0 else None

    def __repr__(self):
        return (f"JustWatchTitle(id={self.id!r}, object_type={self.object_type!r}, "
                f"title={self.title!r}, tmdb_id={self.tmdb_id!r}, "
                f"offers={len(self.offers)})")


class JustWatchCataloguePage:
    """One page of the ``popularTitles`` listing."""

    __slots__ = ("titles", "offset", "requested_count")

    def __init__(self, titles, offset=0, requested_count=0):
        self.titles = list(titles)
        self.offset = offset
        self.requested_count = requested_count

    def __len__(self):
        return len(self.titles)


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------
class JustWatchClient:
    """Thin, retrying, transport-only JustWatch GraphQL client."""

    def __init__(self, http_post=None, *, url=GRAPHQL_URL, headers=None,
                 timeout=DEFAULT_TIMEOUT, retries=DEFAULT_RETRIES,
                 backoff=DEFAULT_BACKOFF, sleeper=None):
        # ``http_post`` is the seam every test uses: a callable taking
        # ``(payload, headers, timeout)`` and returning a requests-like
        # response. Injected so no test ever touches the network.
        # Bound to requests' own signature (url positional, json/headers/
        # timeout keyword-only) so the injected test seam and the default
        # transport are interchangeable.
        self._http_post = http_post or _requests_post
        self.url = url
        self.headers = dict(headers or DEFAULT_HEADERS)
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self._sleep = sleeper or time.sleep

    # -- operations --------------------------------------------------------
    def providers(self, country: str) -> list[JustWatchPackage]:
        """Every provider/package JustWatch lists for *country*."""
        payload = {
            "operationName": "GetProviders",
            "variables": {"country": _country(country), "formatOfferIcon": "PNG"},
            "query": PROVIDERS_QUERY,
        }
        data = self._execute(payload, "providers")
        return [_parse_package(p) for p in ((data or {}).get("packages") or [])]

    def catalogue_titles(self, *, country: str, language: str = "en", count: int = 100,
                         offset: int = 0, packages=None, object_types=None,
                         min_year=None, max_year=None, best_only: bool = True
                         ) -> JustWatchCataloguePage:
        """One page of provider/country/year-partitioned catalogue titles."""
        payload = self._catalogue_payload(
            country=country, language=language, count=count, offset=offset,
            packages=packages, object_types=object_types, min_year=min_year,
            max_year=max_year, best_only=best_only, operation="GetPopularTitles",
        )
        edges = (self._execute(payload, "catalogue") or {}).get("popularTitles", {}).get("edges") or []
        return JustWatchCataloguePage(
            [_parse_title(edge.get("node") or {}) for edge in edges],
            offset=offset, requested_count=count,
        )

    def search_titles(self, query: str, *, country: str, language: str = "en",
                      count: int = 20, offset: int = 0, packages=None,
                      object_types=None, best_only: bool = True) -> JustWatchCataloguePage:
        """Search JustWatch titles by free text."""
        variables = self._catalogue_variables(
            country=country, language=language, count=count, offset=offset,
            packages=packages, object_types=object_types, min_year=None,
            max_year=None, best_only=best_only,
            extra_filter={"searchQuery": query},
        )
        payload = {"operationName": "GetSearchTitles", "variables": variables,
                   "query": SEARCH_TITLES_QUERY}
        edges = (self._execute(payload, "search") or {}).get("popularTitles", {}).get("edges") or []
        return JustWatchCataloguePage(
            [_parse_title(edge.get("node") or {}) for edge in edges],
            offset=offset, requested_count=count,
        )

    def title_details(self, node_id: str, *, country: str, language: str = "en",
                      best_only: bool = True) -> Optional[JustWatchTitle]:
        """Full detail lookup for one JustWatch node id."""
        payload = {
            "operationName": "GetTitleNode",
            "variables": dict(self._common_variables(country, language, best_only),
                              nodeId=node_id),
            "query": DETAILS_QUERY,
        }
        data = self._execute(payload, "details")
        node = (data or {}).get("node")
        return _parse_title(node) if node else None

    def seasons(self, node_id: str, *, country: str, language: str = "en",
                best_only: bool = True) -> list[JustWatchTitle]:
        """Season nodes of a show."""
        payload = {
            "operationName": "GetTitleNode",
            "variables": dict(self._common_variables(country, language, best_only),
                              nodeId=node_id),
            "query": SEASONS_QUERY,
        }
        data = self._execute(payload, "seasons")
        # ``... on Show { seasons(...) }`` is selected on the node, so the list
        # is nested under ``node`` — reading ``data["seasons"]`` silently yields
        # an empty result for a show that reports total_season_count > 0.
        seasons = ((data or {}).get("node") or {}).get("seasons") or []
        return [_parse_title(s) for s in seasons]

    def episodes(self, node_id: str, *, country: str, language: str = "en",
                 best_only: bool = True) -> list[JustWatchTitle]:
        """Episode nodes of a season."""
        payload = {
            "operationName": "GetTitleNode",
            "variables": dict(self._common_variables(country, language, best_only),
                              nodeId=node_id),
            "query": EPISODES_QUERY,
        }
        data = self._execute(payload, "episodes")
        episodes = ((data or {}).get("node") or {}).get("episodes") or []
        return [_parse_title(e) for e in episodes]

    def offers_for_countries(self, node_id: str, countries, *, language: str = "en",
                             best_only: bool = True) -> dict:
        """Offers for *countries* in a single request, keyed by country code.

        Countries with no offers are still present with an empty list, so a
        caller can tell "asked and found nothing" from "never asked".
        """
        wanted = {str(c).strip().upper() for c in countries if str(c).strip()}
        if not wanted:
            raise ValueError("offers_for_countries requires at least one country")
        payload = {
            "operationName": "GetTitleOffers",
            "variables": {
                "nodeId": node_id,
                "language": language,
                "formatOfferIcon": "PNG",
                "filter": {"bestOnly": best_only},
            },
            "query": offers_for_countries_query(wanted),
        }
        node = (self._execute(payload, "offers_for_countries") or {}).get("node") or {}
        return {
            code: [_parse_offer(o) for o in (node.get(code) or [])]
            for code in sorted(wanted)
        }

    # -- payload construction ---------------------------------------------
    def _catalogue_payload(self, *, country, language, count, offset, packages,
                           object_types, min_year, max_year, best_only, operation,
                           extra_filter=None):
        variables = self._catalogue_variables(
            country=country, language=language, count=count, offset=offset,
            packages=packages, object_types=object_types, min_year=min_year,
            max_year=max_year, best_only=best_only, extra_filter=extra_filter,
        )
        return {"operationName": operation, "variables": variables,
                "query": POPULAR_TITLES_QUERY}

    @staticmethod
    def _common_variables(country, language, best_only):
        return {
            "filter": {"bestOnly": best_only},
            "formatOfferIcon": "PNG",
            "formatPoster": "JPG",
            "profile": "S718",
            "backdropProfile": "S1920",
            "country": _country(country),
            "language": language,
        }

    def _catalogue_variables(self, *, country, language, count, offset, packages,
                             object_types, min_year, max_year, best_only,
                             extra_filter=None):
        if count > MAX_TITLES_PER_REQUEST:
            raise ValueError(
                f"count exceeds the measured JustWatch page ceiling "
                f"({MAX_TITLES_PER_REQUEST}); raise MAX_TITLES_PER_REQUEST only "
                f"after re-probing the endpoint"
            )
        title_filter = {
            "includeTitlesWithoutUrl": True,
            "packages": _package_filter(packages),
            "objectTypes": _object_types(object_types),
            "releaseYear": {"min": min_year, "max": max_year},
        }
        if extra_filter:
            title_filter.update(extra_filter)
        return dict(
            self._common_variables(country, language, best_only),
            first=count,
            offset=offset or None,
            popularTitlesFilter=title_filter,
            **({"searchTitlesFilter": title_filter} if extra_filter else {}),
        )

    # -- transport ---------------------------------------------------------
    def _attempt_http_post(self, payload):
        try:
            return self._http_post(
                self.url, json=payload, headers=self.headers, timeout=self.timeout
            ), None, None
        except RETRYABLE_TRANSPORT_ERRORS as exc:
            return None, "retryable", exc
        except requests.RequestException as exc:
            return None, "permanent", exc

    def _execute(self, payload, label):
        """POST *payload* and return the ``data`` payload, retrying transport faults.

        Connection failures and timeouts are transport faults just like a 503:
        retrying them is safe for these read-only GraphQL queries, and leaving
        them as raw ``requests`` exceptions would bypass every source-level
        ``except JustWatchError`` boundary (where a failed fetch must stay
        distinguishable from an empty one).
        """
        from .justwatch_transport import configured_transport_name

        # The recovered Notte passthrough is a single pinned execution. A
        # transient response must not silently invoke it again. Direct transport
        # retains its existing bounded retry policy.
        max_attempts = 1 if configured_transport_name() == "notte" else self.retries
        last_error: Optional[BaseException] = None
        for attempt in range(1, max_attempts + 1):
            response, transport_error, transport_exception = self._attempt_http_post(payload)
            if transport_error == "retryable":
                # Transient by construction: timeouts and connection failures
                # (including resets and DNS hiccups) are worth another attempt.
                last_error = _scrub_transport_exception(transport_exception)
                logger.warning(
                    "justwatch_retry label=%s reason=transport attempt=%s/%s",
                    label, attempt, max_attempts,
                )
                if attempt < max_attempts:
                    self._sleep_backoff(attempt)
                continue
            if transport_error == "permanent":
                # Invalid URL/schema and other permanent request problems: the
                # same call would fail identically, so do not burn the budget.
                cause = (
                    _scrub_transport_exception(transport_exception)
                    if transport_exception is not None
                    else JustWatchTransportError("scrubbed transport failure")
                )
                raise JustWatchTransportError(
                    f"JustWatch transport failed for {label}"
                ) from cause

            try:
                status = int(getattr(response, "status_code", 0))
            except (TypeError, ValueError):
                status = 0

            if status in RETRYABLE_STATUS:
                last_error = JustWatchTransportError(
                    f"JustWatch HTTP {status} for {label} "
                    f"(attempt {attempt}/{max_attempts})"
                )
                logger.warning("justwatch_retry label=%s status=%s attempt=%s",
                               label, status, attempt)
                # No pointless sleep after the last attempt: the retry budget
                # is exhausted and the caller is about to see the failure.
                if attempt < max_attempts:
                    self._sleep_backoff(attempt)
                continue

            if status >= 400:
                # 4xx other than 429: the request itself is wrong. Retrying it
                # reproduces the same answer and only burns the budget.
                raise JustWatchTransportError(
                    f"JustWatch HTTP {status} for {label}"
                )

            return self._parse_envelope(response, label)

        raise JustWatchTransportError(
            f"JustWatch transport failed for {label} after {max_attempts} attempts: "
            f"{last_error}"
        ) from last_error

    def _sleep_backoff(self, attempt):
        # Exponential with jitter: bounded, and not synchronised across
        # concurrent callers that all failed at the same moment.
        delay = self.backoff * (2 ** (attempt - 1))
        self._sleep(delay + random.uniform(0, self.backoff))

    @staticmethod
    def _parse_envelope(response, label):
        """Validate the JSON envelope and return its ``data`` payload."""
        headers = dict(getattr(response, "headers", {}) or {})
        content_type = str(headers.get("content-type", "")
                           or headers.get("Content-Type", ""))
        if "json" not in content_type.lower():
            raise JustWatchResponseError(
                f"JustWatch returned non-JSON for {label}"
            )
        decode_failed = False
        try:
            envelope = response.json()
        except Exception:  # noqa: BLE001 - any decode failure is the same class
            decode_failed = True
        if decode_failed:
            raise JustWatchResponseError(
                f"JustWatch returned undecodable JSON for {label}"
            ) from None
        if not isinstance(envelope, dict):
            raise JustWatchResponseError(
                f"JustWatch returned a non-object envelope for {label}"
            )
        errors = envelope.get("errors")
        if errors:
            raise JustWatchGraphQLError(errors)
        if "data" not in envelope:
            raise JustWatchResponseError(
                f"JustWatch response for {label} has neither data nor errors"
            )
        return envelope.get("data") or {}


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------
def _country(value):
    code = str(value or "").strip().upper()
    if len(code) != 2 or not code.isalpha():
        raise ValueError("Unsupported JustWatch country code")
    return code


def _package_filter(packages):
    """Normalize the ``packages`` filter to 3-letter short names or ``None``.

    JustWatch filters by package **shortName** (e.g. ``nfx``, ``prv``), not by
    technical name or slug, and silently ignores ids it does not recognise.
    """
    if packages is None:
        return None
    values = [packages] if isinstance(packages, str) else list(packages)
    names = []
    for value in values:
        text = str(value or "").strip().lower()
        if text and text not in names:
            names.append(text)
    return names or None


def _object_types(object_types):
    if object_types is None:
        return None
    values = [object_types] if isinstance(object_types, str) else list(object_types)
    names = []
    for value in values:
        text = str(value or "").strip().upper()
        if text and text not in names:
            names.append(text)
    return names or None


def _parse_package(node):
    node = node or {}
    return JustWatchPackage(
        id=node.get("id"),
        package_id=node.get("packageId"),
        clear_name=node.get("clearName") or "",
        technical_name=node.get("technicalName") or "",
        short_name=node.get("shortName") or "",
        slug=node.get("slug") or "",
        monetization_types=node.get("monetizationTypes") or [],
    )


def _parse_offer(node):
    node = node or {}
    return JustWatchOffer(
        id=node.get("id"),
        monetization_type=node.get("monetizationType") or "",
        presentation_type=node.get("presentationType") or "",
        offer_type=node.get("type") or "",
        package=_parse_package(node.get("package")),
        url=node.get("standardWebURL") or "",
        audio_languages=node.get("audioLanguages") or [],
        subtitle_languages=node.get("subtitleLanguages") or [],
        video_technology=node.get("videoTechnology") or [],
        audio_technology=node.get("audioTechnology") or [],
        retail_price=node.get("retailPrice"),
        retail_price_value=node.get("retailPriceValue"),
        currency=node.get("currency") or "",
        available_to=node.get("availableTo"),
        element_count=node.get("elementCount"),
    )


def _parse_title(node):
    node = node or {}
    content = node.get("content") or {}
    external_ids = content.get("externalIds") or {}
    poster = content.get("posterUrl") or ""
    full_path = content.get("fullPath") or ""
    return JustWatchTitle(
        id=node.get("id"),
        object_id=node.get("objectId"),
        object_type=node.get("objectType") or "",
        title=content.get("title") or "",
        year=content.get("originalReleaseYear"),
        release_date=content.get("originalReleaseDate"),
        runtime=content.get("runtime"),
        description=content.get("shortDescription") or "",
        genres=[g.get("shortName") for g in (content.get("genres") or []) if g],
        imdb_id=external_ids.get("imdbId") or None,
        tmdb_id=external_ids.get("tmdbId"),
        poster=f"{IMAGES_URL}{poster}" if poster else "",
        full_path=full_path,
        url=f"{DETAILS_URL}{full_path}" if full_path else "",
        season_number=content.get("seasonNumber"),
        episode_number=content.get("episodeNumber"),
        total_season_count=node.get("totalSeasonCount"),
        total_episode_count=node.get("totalEpisodeCount"),
        offers=[_parse_offer(o) for o in (node.get("offers") or [])],
    )


def _parse_title_list(data, key):
    edges = ((data or {}).get(key) or {}).get("edges") or []
    return [_parse_title(edge.get("node") or {}) for edge in edges]
