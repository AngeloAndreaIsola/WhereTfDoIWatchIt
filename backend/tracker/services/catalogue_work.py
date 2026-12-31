"""Per-source catalogue queue. PostgreSQL partial uniqueness serializes admission."""
from datetime import timedelta
import logging
from threading import Event, Thread
from typing import NamedTuple
from uuid import uuid4

from django.db import DatabaseError, connection, transaction
from django.db.models import Q
from django.db.models.functions import Now
from django.utils import timezone

from availability.sources import source_registry
from tracker.models import CatalogueSourceWork, CatalogueWorkRequester, RefreshRun
from .rate_limit import SOURCE_DAILY_LIMITS, SOURCE_MONTHLY_LIMITS
from .refresh_attribution import attribute_refresh_run

logger = logging.getLogger(__name__)
LEASE = timedelta(minutes=5)
ELIGIBLE = Q(status='pending') | Q(status='running', lease_expires_at__lte=Now())


class SourceGuard:
    audit_id = None
    acquired = False
    heartbeat = None

    def before_fetch(self):
        self.require_lock()
        if self.heartbeat:
            beat = self.heartbeat
            if beat.failed.is_set() or not owned(beat.pk, beat.token).exists():
                beat.interrupted = True
                raise RuntimeError('catalogue ownership uncertain')

    def __init__(self, source):
        self.source = source

    def __enter__(self):
        from .bulk_refresh import _try_source_lock
        connection.ensure_connection()
        self.session = connection.connection
        try:
            self.acquired = _try_source_lock(self.source)
            if self.acquired:
                self.check_session()
            return self
        except BaseException:
            self.discard()
            raise

    def check_session(self):
        if not self.acquired or connection.connection is not self.session or self.session.closed:
            raise RuntimeError('catalogue lock session lost')

    def require_lock(self):
        from .bulk_refresh import _catalogue_lock_key
        self.check_session()
        key = _catalogue_lock_key(self.source)
        # PostgreSQL splits a bigint advisory key into two unsigned OIDs;
        # objsubid=1 distinguishes it from the two-int advisory lock namespace.
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT 1 FROM pg_locks WHERE locktype = 'advisory'
                AND pid = pg_backend_pid() AND granted AND mode = 'ExclusiveLock'
                AND classid = %s AND objid = %s AND objsubid = 1
            """, [(key >> 32) & 0xffffffff, key & 0xffffffff])
            if not cursor.fetchone():
                raise RuntimeError('catalogue source lock lost')

    def discard(self):
        self.acquired = False
        try:
            self.session.close()
        finally:
            connection.close()

    def __exit__(self, kind, value, tb):
        from .bulk_refresh import _release_source_lock
        if self.acquired:
            try:
                self.check_session()
                if not _release_source_lock(self.source):
                    raise RuntimeError('catalogue unlock failed')
                self.acquired = False
            except BaseException:
                logging.getLogger('tracker.services.bulk_refresh').exception(
                    'catalogue_refresh_unlock_failed source=%s', self.source)
                self.discard()
                if kind is None:
                    raise


class Admission(NamedTuple):
    source: str
    id: int
    status: str


@transaction.atomic
def enqueue(sources, refresh=None):
    rows = []
    with connection.cursor() as cursor:
        for source in sorted(set(sources)):
            cursor.execute("""
                INSERT INTO tracker_cataloguesourcework
                    (source, status, requested_at, attempts, last_error)
                VALUES (%s, 'pending', %s, 0, '')
                ON CONFLICT (source) WHERE status IN ('pending','running')
                DO UPDATE SET source = EXCLUDED.source RETURNING id, status
            """, [source, timezone.now()])
            rows.append(Admission(source, *cursor.fetchone()))
    if refresh is not None:
        for row in rows:
            CatalogueWorkRequester.objects.get_or_create(work_id=row.id, availability_refresh=refresh)
    return rows


def safe_recovery(source):
    # Registered catalogue collectors share AvailabilityRefreshService's
    # content and offer upserts, including each JustWatch partition.
    return (source in source_registry.slugs()
            and source_registry.get(source).capabilities.supports_catalogue_sync
            and source not in SOURCE_DAILY_LIMITS and source not in SOURCE_MONTHLY_LIMITS)


def requesters(row):
    return [link.availability_refresh for link in row.catalogueworkrequester_set
            .select_related('availability_refresh').order_by('availability_refresh_id')]


def finish(row, error):
    row.status = 'failed' if error else 'done'
    row.last_error = error
    row.completed_at = Now()
    row.claim_token = row.lease_expires_at = None
    row.save()


@transaction.atomic
def claim(pk, guard):
    guard.require_lock()
    row = CatalogueSourceWork.objects.select_for_update().filter(pk=pk, source=guard.source).first()
    if not row or not CatalogueSourceWork.objects.filter(ELIGIBLE, pk=pk).exists():
        return None, []
    if row.attempts >= 3:
        finish(row, 'claim limit reached without confirmed settlement')
        return 'exhausted', []
    if row.status == 'running' and not safe_recovery(row.source):
        finish(row, 'unconfirmed attempt; reconciliation required')
        return 'unsafe', []
    row.claim_token = uuid4()
    row.status = 'running'
    row.attempts += 1
    row.started_at = Now()
    row.lease_expires_at = Now() + LEASE
    row.save()
    return row.claim_token, requesters(row)


def normalize(source, summary):
    results = summary.get('results') if isinstance(summary, dict) else None
    if isinstance(results, list) and len(results) == 1:
        item = results[0]
        if isinstance(item, dict) and item.get('source') == source:
            if item.get('status') == 'succeeded':
                return ''
            if item.get('status') == 'locked' and item.get('no_fetch') is True:
                return None
            return str(item.get('error') or item.get('status') or 'invalid status') or 'failed'
    return 'invalid catalogue result'


def owned(pk, token):
    return CatalogueSourceWork.objects.filter(pk=pk, status='running', claim_token=token)


@transaction.atomic
def settle(pk, token, guard, error):
    guard.require_lock()
    row = owned(pk, token).filter(source=guard.source).select_for_update().first()
    if not row:
        return 'lost'
    if guard.audit_id:
        attribute_refresh_run(RefreshRun.objects.get(pk=guard.audit_id), requesters(row))
    if error is None:
        row.attempts -= 1
        row.started_at = row.claim_token = row.lease_expires_at = None
        row.status = 'pending'
        row.save()
        return 'refunded'
    finish(row, error)
    return row.status


class Heartbeat(Thread):
    interval = 30
    interrupted = False
    lost = False
    renewed_at = None

    def __init__(self, pk, token):
        super().__init__(daemon=True)
        self.pk, self.token = pk, token
        self.stop, self.ready, self.failed = Event(), Event(), Event()

    def run(self):
        try:
            # Only change the thread-local wrapper, never shared settings.
            settings = connection.settings_dict
            connection.settings_dict = dict(settings, OPTIONS={**settings['OPTIONS'], 'connect_timeout': 5})
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '2s'")
                cursor.execute("SET statement_timeout = '5s'")
            self.ready.set()
            while not self.stop.wait(self.interval):
                if not owned(self.pk, self.token).update(lease_expires_at=Now() + LEASE):
                    self.lost = True
                    return
                self.renewed_at = timezone.now()
        except BaseException:
            self.failed.set()
            logger.exception('catalogue heartbeat failed work=%s', self.pk)
        finally:
            if not self.stop.is_set() or self.lost:
                self.failed.set()
            self.ready.set()
            connection.close()


def execute(pk, token, guard, snapshot, run):
    beat = guard.heartbeat = Heartbeat(pk, token)
    try:
        beat.start()
        if not beat.ready.wait(10) or beat.failed.is_set():
            return 'unknown'
        error = collect(pk, token, guard, snapshot, run)
    finally:
        beat.stop.set()
        if beat.ident is not None:
            beat.join(10)
            if beat.is_alive():
                raise SystemExit('catalogue heartbeat failed to stop')
    if beat.lost or beat.interrupted:
        return 'lost' if beat.lost else 'unknown'
    return settle(pk, token, guard, error)


def collect(pk, token, guard, snapshot, run):
    guard.require_lock()
    if not owned(pk, token).exists():
        return 'lost'
    try:
        result = run(guard.source, guard, snapshot)
        error = normalize(guard.source, result)
    except Exception as exc:
        logger.exception('catalogue runner failed source=%s', guard.source)
        error = str(exc) or type(exc).__name__
    return error


def tick(run):
    if connection.in_atomic_block or not connection.get_autocommit():
        raise RuntimeError('catalogue worker requires autocommit')
    summary = []
    candidates = CatalogueSourceWork.objects.filter(ELIGIBLE).order_by(
        'requested_at', 'source').values_list('pk', 'source')
    for pk, source in candidates:
        with SourceGuard(source) as guard:
            if not guard.acquired:
                continue
            try:
                token, snapshot = claim(pk, guard)
                if token is None:
                    continue
                outcome = token if isinstance(token, str) else execute(pk, token, guard, snapshot, run)
            except DatabaseError:
                logger.exception('catalogue transition uncertain work=%s', pk)
                summary.append((source, 'unknown'))
                break
            summary.append((source, outcome))
    return summary
