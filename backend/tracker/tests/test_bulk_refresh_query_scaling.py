"""Offline SQL profile of a watchlist resolved by a non-default source."""
import os
import re
from collections import Counter, deque
from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.db import connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from availability.models import Offer, Source
from availability.sources import DEFAULT_SOURCE_SLUG
from tracker.models import (
    Movie, MovieIdentityRevision, RefreshRequest, RefreshRequestOutcome,
    RefreshRequestStatus, WatchlistItem,
)
from tracker.services import bulk_refresh as bulk, source_policy
from tracker.tests.availability_factories import local_offer

SIZES = (10, 30)


def normalized(sql):
    sql = re.sub(r'"_django_curs_[^"]+"', '?', sql)
    sql = re.sub(r"'[^']*'|\b\d+\b|\"s\d+_x\d+\"", "?", sql)
    return re.sub(r"\?(?:, \?)+", "?", sql)


class BulkRefreshScalingTests(TestCase):
    def measure(self, size, gate):
        movies = Movie.objects.bulk_create([
            Movie(tmdb_id=900000 + i, title=f"Fixture {i}") for i in range(size)
        ])
        MovieIdentityRevision.objects.bulk_create([
            MovieIdentityRevision(movie=m, tmdb_id=m.tmdb_id, content_type=m.content_type,
                                  origin=MovieIdentityRevision.Origin.CAPTURED) for m in movies
        ])
        WatchlistItem.objects.bulk_create([WatchlistItem(movie=m, user_id=1) for m in movies])
        offer = local_offer(movies[0], country="NL")
        source, _ = Source.objects.get_or_create(slug="watchmode", defaults={"name": "Watchmode"})
        offer.source = source
        offer.save(update_fields=["source"])
        Offer.objects.bulk_create([
            Offer(identity=f"fixture-{m.pk}", source=source, country=offer.country, provider=offer.provider,
                  tmdb_id=m.tmdb_id, content_type=m.content_type, offer_type=offer.offer_type)
            for m in movies[1:]
        ])
        service = MagicMock()
        limiter = MagicMock()
        limiter.remaining.return_value = size + 1
        with (
            patch.dict(os.environ, {source_policy.LADDER_ENV_VAR: str(int(gate))}),
            patch.object(bulk, "resolve_source_country", return_value="NL"),
            patch.object(bulk.AvailabilityRefreshService, "refresh_content") as other_fetch,
            patch.object(connection, "queries_log", deque()),
            CaptureQueriesContext(connection) as queries,
        ):
            result = bulk.process_watchlist_refresh(budget=size, refresh_service=service, limiter=limiter)
            counts = Counter(normalized(q["sql"]) for q in queries)
        print(f"gate={gate} size={size} statements={sum(counts.values())}")
        for sql, count in counts.most_common():
            print(count, sql)
        self.assertEqual(result["skipped_policy_gated"], size if gate else 0)
        self.assertEqual(result["refreshed"], 0 if gate else size)
        self.assertEqual(service.refresh_content.call_count, 0 if gate else size)
        other_fetch.assert_not_called()
        return sum(counts.values())

    def test_sweep_query_growth(self):
        profiles = {}
        for gate in (False, True):
            totals = []
            for size in SIZES:
                with transaction.atomic():
                    totals.append(self.measure(size, gate))
                    transaction.set_rollback(True)
            profiles[gate] = totals
        print(SIZES, profiles)
        for gate, (small, large) in profiles.items():
            with self.subTest(gate=gate):
                self.assertLessEqual(large - small, (SIZES[1] - SIZES[0]) * (38 if gate else 39))

    def test_mixed_sweep_decisions(self):
        fresh, stale, unseen, negative, unowned = movies = [
            Movie.objects.create(tmdb_id=i, title=str(i)) for i in range(101, 106)
        ]
        series = Movie.objects.create(tmdb_id=unseen.tmdb_id, title="Series", content_type="series")
        WatchlistItem.objects.bulk_create([
            WatchlistItem(movie=m, user_id=1) for m in [*movies[:-1], series]
        ])
        WatchlistItem.objects.create(movie=unowned, user_id=2)
        local_offer(fresh, country="NL")
        old = local_offer(stale, country="NL")
        Offer.objects.filter(pk=old.pk).update(last_seen=timezone.now() - timedelta(days=30))
        local_offer(unseen, country="US")
        local_offer(series, country="NL")
        RefreshRequest.objects.create(
            movie=negative, country="NL", source=DEFAULT_SOURCE_SLUG,
            status=RefreshRequestStatus.DONE, outcome=RefreshRequestOutcome.TITLE_NOT_FOUND,
        )
        limiter = MagicMock()
        limiter.remaining.return_value = 10
        with (
            patch.dict(os.environ, {source_policy.LADDER_ENV_VAR: "0"}),
            patch.object(bulk, "resolve_source_country", return_value="NL"),
            patch.object(bulk.AvailabilityRefreshService, "refresh_content") as fetch,
        ):
            result = bulk.process_watchlist_refresh(budget=10, limiter=limiter, content_types=("movie",))
        self.assertEqual([
            (call.args[0].tmdb_id, call.args[0].content_type, call.kwargs["country"])
            for call in fetch.call_args_list
        ], [(103, "movie", "NL"), (102, "movie", "NL")])
        self.assertEqual(result["skipped_cached"], 1)
        self.assertEqual(result["skipped_upstream_missing"], 1)
        self.assertEqual(result["remaining_budget"], 8)
