"""Unit tests for watchability evaluation engine."""
from django.test import TestCase
from tracker.models import Movie, Preference, Provider, Subscription
from tracker.services.offers import Offer
from tracker.services.watchability import (
    RefreshState,
    WatchabilityStatus,
    evaluate_watchability as _evaluate_watchability,
)

from tracker.services.access import build_explicit_access, build_user_access
from tracker.tests.reviewed_entitlement import reviewed_access


def evaluate_watchability(movie, offers, preference, *, current_country=None, user_subscriptions=None, **kwargs):
    access = (build_user_access(preference.user_id) if user_subscriptions is None
              else build_explicit_access(user_subscriptions))
    access = reviewed_access(offers, access, current_country=current_country or preference.current_country)
    return _evaluate_watchability(movie, offers, preference, current_country=current_country, access=access, **kwargs)


class WatchabilityEvaluationTests(TestCase):
    def setUp(self):
        self.movie = Movie.objects.create(
            tmdb_id=1001,
            title="Inception",
            year=2010,
            content_type="movie",
        )
        self.provider_netflix, _ = Provider.objects.get_or_create(
            slug="netflix",
            defaults={"name": "Netflix", "is_enabled": True},
        )
        self.provider_prime, _ = Provider.objects.get_or_create(
            slug="prime",
            defaults={"name": "Prime Video", "is_enabled": True},
        )
        Subscription.objects.create(
            user_id=1,
            provider=self.provider_netflix,
            name="Netflix",
        )
        self.pref = Preference.objects.create(
            user_id=1,
            audio_languages=["EN", "JA"],
            subtitle_languages=["EN"],
            candidate_countries=["JP", "IT"],
            vpn_enabled=True,
        )

    def test_watchable_here(self):
        offers = [Offer(
            country="US",
            service="netflix",
            offer_type="subscription",
            quality="4k",
            url="https://netflix.com/watch/1",
            audio_languages=["EN"],
            subtitle_languages=["EN"],
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
        )
        self.assertEqual(res.status, WatchabilityStatus.WATCHABLE_HERE)
        self.assertEqual(res.status_symbol, "🟢")
        self.assertIsNotNone(res.best_offer)
        self.assertEqual(res.best_offer.country, "US")

    def test_watchable_vpn(self):
        offers = [Offer(
            country="JP",
            service="netflix",
            offer_type="subscription",
            quality="hd",
            url="https://netflix.com/watch/jp",
            audio_languages=["EN"],
            subtitle_languages=["EN"],
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
        )
        self.assertEqual(res.status, WatchabilityStatus.WATCHABLE_VPN)
        self.assertEqual(res.status_symbol, "🟡")
        self.assertEqual(res.best_offer.country, "JP")

    def test_unconfigured_vpn_country_not_recommended(self):
        offers = [Offer(
            country="BR",
            service="netflix",
            offer_type="subscription",
            quality="4k",
            url="https://netflix.com/watch/br",
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
        )
        # Offers exist, so the title is available somewhere — just not in a
        # region this user can reach. That is 🟠, never ⚫ (reserved for
        # canonical unavailability).
        self.assertEqual(res.status, WatchabilityStatus.AVAILABLE_ELSEWHERE)
        self.assertEqual(res.status_symbol, "🟠")
        self.assertIsNone(res.best_offer)
        self.assertTrue(any("not in your configured VPN regions" in exp for exp in res.explanation))

    def test_confirmed_rent_is_payable_without_entitlement(self):
        offers = [Offer(
            country="US",
            service="prime",
            offer_type="rent",
            quality="hd",
            audio_languages=["EN"],
            url="https://amazon.com/rent",
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
        )
        self.assertEqual(res.status, WatchabilityStatus.PURCHASE_ONLY)
        self.assertEqual(res.status_symbol, "🟣")
        self.assertFalse(res.purchase_offers[0].is_entitled)
        self.assertTrue(res.purchase_offers[0].requires_payment)

    def test_free_with_ads_counts_as_a_free_offer(self):
        """``free_with_ads`` (AVOD) is a free stream, not a rent/buy.

        Tubi, Pluto TV, YouTube, Mediaset AVOD, ABC iview, PBS and JustWatch
        ``ADS`` all persist ``free_with_ads``; excluding it silently dropped
        every one of their offers from watchability and the detail pipeline.
        """
        offers = [Offer(
            country="US",
            service="tubi",
            offer_type="free_with_ads",
            quality="hd",
            url="https://tubitv.com/watch/1",
            audio_languages=["EN"],
            subtitle_languages=["EN"],
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
            user_subscriptions={"tubi"},
        )
        self.assertEqual(res.status, WatchabilityStatus.WATCHABLE_HERE)
        self.assertEqual(res.status_symbol, "🟢")
        self.assertEqual(len(res.watchable_offers), 1)
        self.assertTrue(res.watchable_offers[0].is_qualifying_offer_type)

    def test_positive_canonical_availability_never_reads_unavailable(self):
        """Regression: a title with offers must never show ⚫ "Not available".

        Platoon (NL): the only local offer is a *rent* one and every
        subscription sits in an unconfigured region, so nothing qualifies for
        the user — but the title is demonstrably available. The watchlist badge
        contradicted the canonical verdict (and the report's own
        ``available_countries``) by rendering ⚫.
        """
        offers = [Offer(
            country="NL",
            service="rakuten_tv",
            offer_type="rent",
            quality="hd",
            audio_languages=["EN"],
            url="https://rakuten.tv/nl/platoon",
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="NL",
            user_subscriptions=set(),
        )
        self.assertNotEqual(res.status, WatchabilityStatus.NOT_WATCHABLE)
        self.assertEqual(res.status, WatchabilityStatus.PURCHASE_ONLY)
        self.assertEqual(res.status_symbol, "🟣")
        self.assertEqual(res.status_label, "Available — rental or purchase")

    def test_explicit_worldwide_scraped_source_stays_unverified(self):
        # G2: scraped presence is not verified entitlement; territory/language
        # facts remain visible but offer must not auto-grant as watchable.
        offers = [Offer(
            country="BR",
            service="scraped_site",
            offer_type="free",
            quality="hd",
            url="https://scraped.site/watch",
            audio_languages=["EN"],
            subtitle_languages=["EN"],
            is_scraped_source=True,
            territorial_scope="worldwide",
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
            user_subscriptions={"scraped_site"},
        )
        self.assertNotEqual(res.status, WatchabilityStatus.WATCHABLE_HERE)
        self.assertEqual(len(res.watchable_offers), 0)
        self.assertEqual(len(res.excluded_offers), 1)
        self.assertFalse(res.excluded_offers[0].is_entitled)
        self.assertTrue(res.excluded_offers[0].is_language_match)

    def test_scraped_source_fails_language_match_and_remains_unverified(self):
        offers = [Offer(
            country="BR",
            service="scraped_site",
            offer_type="free",
            quality="hd",
            url="https://scraped.site/watch",
            audio_languages=["FR"],
            subtitle_languages=["FR"],
            is_scraped_source=True,
            territorial_scope="worldwide",
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
            user_subscriptions={"scraped_site"},
        )
        # G2: scraped source is never entitled; language mismatch is still reported.
        self.assertEqual(res.status, WatchabilityStatus.AVAILABLE_ELSEWHERE)
        self.assertEqual(len(res.excluded_offers), 1)
        self.assertFalse(res.excluded_offers[0].is_language_match)
        self.assertFalse(res.excluded_offers[0].is_entitled)
        self.assertIn("Does not satisfy language rules", res.excluded_offers[0].rejection_reasons)

    def test_local_offer_wins_over_vpn_when_best(self):
        offers = [
            Offer(
                country="IN",
                service="prime",
                offer_type="subscription",
                quality="4k",
                url="https://primevideo.in/test",
                audio_languages=["EN"],
                subtitle_languages=["EN"],
            ),
            Offer(
                country="IT",
                service="prime",
                offer_type="subscription",
                quality="hd",
                url="https://primevideo.it/test",
                audio_languages=["EN"],
                subtitle_languages=["EN"],
            ),
        ]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="IT",
            user_subscriptions={"prime"},
        )
        self.assertEqual(res.best_offer.country, "IT")
        self.assertTrue(res.best_offer.is_current_country)

    def test_unknown_language_marked_as_unknown(self):
        offers = [Offer(
            country="US",
            service="scraped_site",
            offer_type="free",
            quality="hd",
            url="https://scraped.site/watch",
            audio_languages=[],
            subtitle_languages=[],
            is_scraped_source=True,
        )]
        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
            user_subscriptions={"scraped_site"},
        )
        self.assertEqual(res.status, WatchabilityStatus.UNKNOWN)
        self.assertEqual(res.status_symbol, "⚪")
        self.assertEqual(res.status_label, "Unknown")
        self.assertEqual(len(res.excluded_offers), 1)
        self.assertIsNone(res.excluded_offers[0].is_language_match)
        self.assertIn("Language information unknown", res.excluded_offers[0].rejection_reasons)


class RefreshStateBadgeTests(TestCase):
    """With no offers stored, the queue's evidence picks the badge.

    A completed source request is not proof of global absence; the canonical
    availability report owns definitive negative evidence.
    """

    def setUp(self):
        self.movie = Movie.objects.create(
            tmdb_id=2001, title="Nothing Yet", year=2021, content_type="movie"
        )
        netflix, _ = Provider.objects.get_or_create(
            slug="netflix",
            defaults={"name": "Netflix", "is_enabled": True},
        )
        Subscription.objects.create(
            user_id=1, provider=netflix, name="Netflix"
        )
        self.pref = Preference.objects.create(
            user_id=1,
            audio_languages=["EN"],
            subtitle_languages=["EN"],
            candidate_countries=["US"],
        )

    def _evaluate(self, refresh_state):
        return evaluate_watchability(
            self.movie,
            [],
            self.pref,
            current_country="US",
            refresh_state=refresh_state,
        )

    def test_checked_but_empty_reads_unknown_without_global_negative_evidence(self):
        res = self._evaluate(RefreshState.CHECKED)

        self.assertEqual(res.status, WatchabilityStatus.UNKNOWN)
        self.assertEqual(res.status_symbol, "⚪")
        self.assertEqual(res.status_label, "Unknown — no offers verified")
        self.assertEqual(res.refresh_state, RefreshState.CHECKED)

    def test_pending_but_never_checked_reads_checking(self):
        res = self._evaluate(RefreshState.PENDING)

        self.assertEqual(res.status, WatchabilityStatus.CHECKING)
        self.assertEqual(res.status_symbol, "🔵")
        self.assertEqual(res.status_label, "Checking availability…")
        self.assertEqual(res.refresh_state, RefreshState.PENDING)

    def test_failed_attempt_reads_unknown_with_a_reason(self):
        res = self._evaluate(RefreshState.FAILED)

        self.assertEqual(res.status, WatchabilityStatus.UNKNOWN)
        self.assertEqual(res.status_symbol, "⚪")
        self.assertEqual(res.status_label, "Unknown — last check failed")
        self.assertEqual(res.refresh_state, RefreshState.FAILED)

    def test_no_queue_knowledge_reads_plain_unknown(self):
        res = self._evaluate(None)

        self.assertEqual(res.status, WatchabilityStatus.UNKNOWN)
        self.assertEqual(res.status_symbol, "⚪")
        self.assertEqual(res.status_label, "Unknown")
        self.assertIsNone(res.refresh_state)

    def test_known_offers_win_over_a_queued_recheck(self):
        offers = [Offer(
            country="US",
            service="netflix",
            offer_type="subscription",
            quality="hd",
            url="https://netflix.com/watch/1",
            audio_languages=["EN"],
            subtitle_languages=["EN"],
        )]

        res = evaluate_watchability(
            self.movie,
            offers,
            self.pref,
            current_country="US",
            refresh_state=RefreshState.PENDING,
        )

        self.assertEqual(res.status, WatchabilityStatus.WATCHABLE_HERE)
        self.assertEqual(res.status_symbol, "🟢")
        # The queue state stays visible even though it did not decide.
        self.assertEqual(res.refresh_state, RefreshState.PENDING)

    def test_to_dict_exposes_refresh_state(self):
        res = self._evaluate(RefreshState.CHECKED)

        self.assertEqual(res.to_dict()["refresh_state"], RefreshState.CHECKED)
        self.assertEqual(res.to_dict()["status_symbol"], "⚪")
