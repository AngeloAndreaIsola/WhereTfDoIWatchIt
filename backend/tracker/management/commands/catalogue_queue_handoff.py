"""Offline queue transfer. All producers and workers must remain stopped (§4)."""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from tracker.models import CatalogueRefreshRequest, CatalogueSourceWork, CatalogueWorkRequester
from tracker.services.catalogue_work import enqueue, requesters
from tracker.services.refresh_attribution import attribute_catalogue_marker, refreshes_for_marker


def verify(condition):
    if not condition:
        raise CommandError('Membership verification failed; stay paused')


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, parser):
        direction = parser.add_mutually_exclusive_group(required=True)
        direction.add_argument('--to-work', action='store_true')
        direction.add_argument('--to-legacy', action='store_true')
        parser.add_argument('--apply', action='store_true')

    def handle(self, *args, **options):
        forward = options['to_work']
        pending = CatalogueRefreshRequest.objects.filter(status='pending')
        active = CatalogueSourceWork.objects.filter(status__in=['pending', 'running'])
        with transaction.atomic():
            marker = pending.select_for_update().first()
            rows = list(active.select_for_update().order_by('source'))
            sources = set(marker.sources if marker else [])
            people = set(refreshes_for_marker(marker) if marker else [])
            if not forward:
                for row in rows:
                    sources.add(row.source)
                    people.update(requesters(row))
            target = 'work' if forward else 'legacy'
            self.stdout.write(f'To {target}: {len(sources)} sources, {len(people)} requesters. '
                              'Keep both versions paused until verified.')
            if any(row.status == 'running' or row.attempts for row in rows):
                raise CommandError('Unconfirmed attempt; reconcile before handoff')
            if not options['apply']:
                self.stdout.write('Preview only; pass --apply to transfer')
                return
            if forward and marker:
                self.to_work(marker, sources, people)
                verify(not pending.exists())
            elif not forward and rows:
                self.to_legacy(marker, sources, people, rows)
                verify(not active.exists())
        if (pending if forward else active).exists():
            raise CommandError('More work detected after commit; stay paused')
        self.stdout.write('Verify all old writers exited and recheck before resume.')

    def to_work(self, marker, sources, people):
        verify(sources and all(isinstance(s, str) and s for s in sources))
        admissions = enqueue(sources)
        work = CatalogueSourceWork.objects.filter(pk__in=[r.id for r in admissions], status='pending')
        verify(set(work.values_list('source', flat=True)) == sources)
        for row in work.order_by('source'):
            expected = set(requesters(row)) | people
            for person in sorted(people, key=lambda p: p.pk):
                CatalogueWorkRequester.objects.get_or_create(work=row, availability_refresh=person)
            verify(set(requesters(row)) == expected)
        marker.status = 'moved'
        marker.completed_at = timezone.now()
        marker.save(update_fields=['status', 'completed_at'])

    def to_legacy(self, marker, sources, people, rows):
        marker = marker or CatalogueRefreshRequest()
        marker.sources = sorted(sources)
        marker.save()
        attribute_catalogue_marker(marker, sorted(people, key=lambda p: p.pk))
        marker.refresh_from_db()
        verify(marker.status == 'pending' and marker.sources == sorted(sources))
        verify(set(refreshes_for_marker(marker)) == people)
        count = CatalogueSourceWork.objects.filter(pk__in=[r.pk for r in rows]).update(
            status='failed', completed_at=timezone.now(), last_error='handed back to legacy',
            lease_expires_at=None, claim_token=None,
        )
        verify(count == len(rows))
