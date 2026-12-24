"""Targeted persistence must preserve the caller-owned transaction's error."""
from decimal import Decimal
from unittest.mock import patch

from django.db import DataError, connection, transaction
from django.test import TransactionTestCase

from availability.domain.enums import ContentType, MatchMethod, OfferType, SourceType
from availability.domain.models import ProviderOffer
from availability.models import (
    ContentMapping, Country, Offer, OfferEvidence, OfferPrice, ProviderContent,
    Source, SyncCursor, SyncRun,
)
from availability.services.refresh import AvailabilityRefreshService
from availability.services.write_barrier import writer_barrier
from availability.sources.base import SourceCapabilities
from config.test_database import TEST_NAME, require_disposable_database
from tracker.models import Movie, MovieIdentityRevision, Provider


class _SyntheticSource:
    slug = "targeted_error_test"
    capabilities = SourceCapabilities()


class TargetedPersistErrorPreservationTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        require_disposable_database(connection)
        if not str(connection.settings_dict["NAME"]).startswith(TEST_NAME):
            raise RuntimeError("Run only in the runner-created disposable test database")
        super().setUpClass()

    def setUp(self):
        super().setUp()
        blocker = patch("socket.socket.connect", side_effect=AssertionError("network blocked"))
        blocker.start()
        self.addCleanup(blocker.stop)
        self.provider = Provider.objects.create(
            slug="targeted-error-test", name="Synthetic provider", is_enabled=True,
        )
        self.source = Source.objects.create(
            slug=_SyntheticSource.slug, name="Synthetic source", type=SourceType.API,
        )
        Country.objects.get_or_create(
            code="NL", defaults={"name": "Netherlands", "enabled": True},
        )
        self.movie = Movie.objects.create(
            tmdb_id=990001, content_type=ContentType.MOVIE,
            title="Synthetic title", canonical_title="Synthetic title", year=2001,
        )
        self.content = ProviderContent.objects.create(
            provider=self.provider, source=self.source, provider_content_id="synthetic-native",
            content_type=ContentType.MOVIE, title="Synthetic title",
            provider_url="https://synthetic.invalid/title",
        )
        self.mapping = ContentMapping.objects.create(
            provider=self.provider, source=self.source, content=self.content,
            provider_content_id=self.content.provider_content_id,
            content_type=ContentType.MOVIE, tmdb_id=self.movie.tmdb_id,
            confidence=0.95, match_method=MatchMethod.EXTERNAL_ID,
        )
        self.offer = ProviderOffer(
            provider_id=self.provider.slug, provider_content_id=self.content.provider_content_id,
            country="NL", content_type=ContentType.MOVIE, tmdb_id=self.movie.tmdb_id,
            season_number=None, episode_number=None, offer_type=OfferType.RENT,
            provider_url=self.content.provider_url, price_amount=Decimal("3.99"),
            price_currency="EUR",
        )
        self.service = AvailabilityRefreshService(source=_SyntheticSource())

    @staticmethod
    def _snapshot():
        return {
            model.__name__: list(model.objects.order_by("pk").values())
            for model in (
                Movie, MovieIdentityRevision, ProviderContent, ContentMapping,
                Offer, OfferEvidence, OfferPrice, SyncRun, SyncCursor,
            )
        }

    def _fail_after_real_price_write(self, fail):
        before = self._snapshot()
        record = self.service.prices.record
        observed = []

        def write_then_fail(**kwargs):
            price = record(**kwargs)
            offer = kwargs["offer"]
            # Prove these writes really took place in the same transaction,
            # before injecting the error; rollback must remove all of them.
            observed.append((
                connection.in_atomic_block,
                Offer.objects.filter(pk=offer.pk).exists(),
                OfferEvidence.objects.filter(offer_identity=offer.identity, source=self.source).exists(),
                OfferPrice.objects.filter(pk=price.pk, amount=Decimal("3.99"), currency="EUR").exists(),
                SyncRun.objects.filter(pk=offer.sync_run_id).exists(),
            ))
            fail()

        caught = None
        with (
            patch.object(self.service.prices, "record", side_effect=write_then_fail),
            patch.object(self.service.sync_runs, "mark_failed", wraps=self.service.sync_runs.mark_failed) as mark_failed,
        ):
            try:
                # Match the recovery caller's writer barrier and row-lock order.
                with writer_barrier("synthetic targeted error"), transaction.atomic():
                    ProviderContent.objects.select_for_update().get(pk=self.content.pk)
                    ContentMapping.objects.select_for_update().get(pk=self.mapping.pk)
                    self.service.persist_targeted_offers([self.offer], source_model=self.source)
            except Exception as exc:
                caught = exc

        self.assertEqual(observed, [(True, True, True, True, True)])
        self.assertEqual(self._snapshot(), before)
        mark_failed.assert_not_called()
        return caught

    def test_preserves_original_runtime_error_instance(self):
        original = RuntimeError("synthetic targeted price failure")

        def fail():
            raise original

        self.assertIs(self._fail_after_real_price_write(fail), original)

    def test_preserves_postgresql_sqlstate_after_broken_transaction(self):
        def fail():
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")

        caught = self._fail_after_real_price_write(fail)
        self.assertIsInstance(caught, DataError)
        self.assertEqual(caught.__cause__.sqlstate, "22012")
