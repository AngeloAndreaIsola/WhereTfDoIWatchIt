from datetime import datetime, timezone
from time import perf_counter
from unittest.mock import patch

from django.db import connection
from django.test.utils import CaptureQueriesContext

from availability.models import ContentMapping, Offer, OfferPrice, ProviderContent
from tracker.models import Movie
from tracker.tests.test_c161_catalogue_coverage import CatalogueCoverageTestCase


BENCHMARK = False


def watchability():
    price = dict(amount='5.0000', currency='EUR', source='recon-source-a', source_offer_id='',
                 observed_at=None, is_current=True, is_from=False, validation_error='')
    reasons = ['Plan access unconfirmed', 'Language information unknown',
               'Available in US, but VPN access is disabled']
    excluded = []
    for country, slug, name in [('NL', 'recon-netflix', 'Netflix'), ('US', 'recon-prime', 'Prime Video')]:
        local = country == 'NL'
        excluded.append(dict(
            country=country, service=slug, offer_type='subscription', quality='', url='',
            audio_languages=[], subtitle_languages=[], price_info='', service_display=name,
            is_qualifying_offer_type=True, is_user_subscribed=False, is_language_match=None,
            is_current_country=local, is_candidate_country=False, is_watchable=False,
            rejection_reasons=reasons[:2] if local else reasons, access_type='subscription',
            access_label=reasons[0], locality='local' if local else 'out_of_reach',
            is_accessible=False, is_entitled=False, content_type='movie', tmdb_id=1,
            entitlement=dict(verdict='UNKNOWN', reason='PACKAGE_UNRESOLVED', provider=slug,
                             offer_type='subscription', offer_country=country, evidence_state='verified',
                             caveats=[], observed_at='2026-01-01T00:00:00+00:00'),
            source_package_id=None, source_package_label=None, price=price if local else None,
            prices=[price] if local else [], requires_payment=False, available_from=None,
            available_until=None, season_number=None, episode_number=None,
        ))
    return dict(
        status='unknown', source_reported_offers=[], last_known_offers=[], status_label='Unknown',
        status_symbol='⚪', best_offer=None, watchable_offers=[], vpn_offers=[], purchase_offers=[],
        excluded_offers=excluded, explanation=reasons, refresh_state=None, availability_evidence=None,
        last_seen_at=None, last_known=None,
        access_flags=dict(present_access_types=['subscription'], available_access_types=[],
                          has_subscription=False, has_addon=False, has_free=False, has_free_with_ads=False,
                          has_rent=False, has_buy=False, requires_payment_only=False),
    )


def matched(number, title, kind='movie'):
    return dict(id=f'matched_{kind}_{number}', tmdb_id=number, source='matched',
                source_indicator='Official', title=title, year=None, poster_path='', content_type=kind,
                provider=dict(slug='recon-netflix', name='Netflix', category='official'),
                watchability=None, unofficial_details=None, watch_url=None, is_watched=None,
                last_seen='2026-01-01T00:00:00Z')


class CatalogueSpeedParityTests(CatalogueCoverageTestCase):
    def test_full_page_skips_offscreen_offers_and_matched_details(self):
        for i in (1, 2):
            Movie.objects.create(tmdb_id=i, title=f'Movie {i}', content_type='movie')
            self.offer(tmdb_id=i, provider_content_id=f'movie-{i}')
        self.mapping(self.entry('Other'), 3)
        with patch('tracker.services.unified_catalogue._as_matched_item',
                   side_effect=AssertionError('offscreen matched detail loaded')):
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get('/api/catalog/unified/?page_size=1')
        self.assertEqual(response.json()['count'], 3)
        self.assertEqual(response.json()['results'][0]['title'], 'Movie 2')
        claims = [q['sql'] for q in queries if 'movie-2' in q['sql']]
        self.assertTrue(claims)
        self.assertNotIn('movie-1', str(claims))
        tail = self.client.get('/api/catalog/unified/?page_size=1&page=3').json()
        self.assertEqual(tail['results'][0]['title'], 'Other')
        self.assertFalse(tail['has_next'])

    def test_answers(self):
        with patch('django.utils.timezone.now', return_value=datetime(2026, 1, 1, tzinfo=timezone.utc)):
            Movie.objects.create(pk=101, tmdb_id=1, title='Alpha', content_type='movie')
            for i, name in enumerate(['Alpha', 'Beta', 'Cold', 'Gone', 'Ended', 'Disputed'], 1):
                self.mapping(self.entry(name), i)
                row = self.offer(tmdb_id=i, country=self.nl, provider_content_id=name,
                                 currently_available=i != 4,
                                 available_until=datetime(2025, 1, 1, tzinfo=timezone.utc) if i == 5 else None,
                                 last_seen=datetime(2025, 1, 1, tzinfo=timezone.utc) if i == 3 else None)
                if i == 1:
                    OfferPrice.objects.create(source=self.source_a, offer_identity=row.identity,
                                              provider_slug=self.netflix.slug, country_code='NL',
                                              content_type='movie', tmdb_id=1, amount=5,
                                              currency='EUR', offer_type=row.offer_type)
            self.offer(tmdb_id=7, provider_content_id='Disputed', source=self.source_b, country=self.nl)
            self.offer(tmdb_id=1, provider=self.prime, source=self.source_b)
            self.mapping(self.entry('Series', content_type='series'), 1)
            self.offer(tmdb_id=1, content_type='series', provider_content_id='Series', country=self.nl)
            Offer.objects.exclude(tmdb_id=3).update(last_seen=datetime(2026, 1, 1, tzinfo=timezone.utc))
            ProviderContent.objects.all().update(last_seen=datetime(2026, 1, 1, tzinfo=timezone.utc))
            answers = []
            for path in ['coverage/?provider=recon-netflix&country=NL',
                         'unified/?page_size=2&current_country=NL',
                         'unified/?page_size=2&page=2&sort=title_asc',
                         'unified/?country=NL&type=series']:
                with CaptureQueriesContext(connection) as queries:
                    response = self.client.get('/api/catalog/' + path)
                self.assertEqual(response.status_code, 200)
                self.assertLessEqual(len(queries), 12 if path.startswith('coverage') else 20)
                answers.append(response.json())
            alpha = matched(1, 'Alpha')
            del alpha['last_seen']
            alpha.update(id='official_101', source='official', watchability=watchability())
            expected = [
                dict(provider=dict(slug='recon-netflix', name='Netflix'), country='NL',
                     generated_at='2026-01-01T00:00:00Z',
                     titles=dict(known=8, confirmed_included_or_free=3, confirmed_extra_payment=0,
                                 source_reported=0, last_seen_earlier=1, uncertain=2, not_available_now=2),
                     service_wide=dict(catalogue_entries=7, unmatched_entries=0, entries_not_listed=0),
                     reads=dict(state='no_recorded_read', last_catalogue_read_at=None,
                                last_title_check_at=None, latest_incomplete=False, sources=[])),
                dict(count=7, page=1, page_size=2, total_pages=4, has_next=True, has_previous=False,
                     results=[alpha, matched(2, 'Beta')]),
                dict(count=7, page=2, page_size=2, total_pages=4, has_next=True, has_previous=True,
                     results=[matched(3, 'Cold'), matched(6, 'Disputed')]),
                dict(count=1, page=1, page_size=24, total_pages=1, has_next=False, has_previous=False,
                     results=[matched(1, 'Series', 'series')]),
            ]
            for actual, baseline in zip(answers, expected, strict=True):
                self.assertEqual(actual, baseline)
            with CaptureQueriesContext(connection) as queries:
                first = self.client.get('/api/catalog/unified/?page_size=1&current_country=NL')
            self.assertEqual(first.json(), dict(expected[1], page_size=1, total_pages=7, results=[alpha]))
            self.assertLessEqual(len(queries), 20)
            with CaptureQueriesContext(connection) as captured:
                self.client.get('/api/catalog/coverage/?provider=recon-netflix&country=NL')
            sql = [q['sql'] for q in captured if 'FROM "availability_contentmapping"' in q['sql']]
            self.assertFalse(any('JOIN "availability_providercontent"' in q for q in sql),
                             'loaded discovery rows for non-season mappings')
            prices = [q['sql'] for q in captured if 'FROM "availability_offerprice"' in q['sql']]
            self.assertTrue(all('"variants"' in q.partition(' WHERE ')[2] for q in prices))

    def test_benchmark(self):
        if not BENCHMARK:
            self.skipTest('manual benchmark')
        Movie.objects.bulk_create([Movie(tmdb_id=i, title=f'Title {i}', content_type='movie')
                                   for i in range(1, 830)])
        entries = ProviderContent.objects.bulk_create([
            ProviderContent(provider=self.netflix if i <= 9200 else self.prime,
                            source=self.source_a, provider_content_id=str(i), identity=str(i),
                            title=f'Title {i}', content_type='movie') for i in range(1, 28701)])
        ContentMapping.objects.bulk_create([
            ContentMapping(provider=e.provider, source=self.source_a, content=e,
                           provider_content_id=e.identity, content_type='movie',
                           tmdb_id=i, match_method='title_year') for i, e in enumerate(entries, 1)])
        Offer.objects.bulk_create([
            Offer(provider=e.provider, source=self.source_a, country=self.nl if i <= 9200 else self.us,
                  provider_content_id=e.identity, identity=e.identity, content_type='movie',
                  tmdb_id=i, offer_type='subscription') for i, e in enumerate(entries[:23700], 1)])
        times = []
        for path in ['unified/?page_size=24&current_country=NL',
                     'coverage/?provider=recon-netflix&country=NL']:
            for _ in range(3):
                start = perf_counter()
                response = self.client.get('/api/catalog/' + path)
                self.assertEqual(response.status_code, 200)
                times.append(round(perf_counter() - start, 3))
        print('Unified then coverage (seconds):', times)
