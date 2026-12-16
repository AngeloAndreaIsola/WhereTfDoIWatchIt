"""Rehearse the reviewed BBC Office mapping correction on disposable PostgreSQL."""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from availability.domain.enums import ContentType, MatchMethod
from availability.models import ContentMapping, Offer
from availability.services.identity_policy import reviewed_provider_series_tmdb_id
from availability.services.mapping_correction_impact import (
    MappingCorrectionImpactPlanner,
    compute_digest,
)
from availability.services.write_barrier import (
    MaintenanceInProgress,
    acquire_maintenance_barrier,
)
from config.test_database import require_disposable_database


BBC = "bbc_iplayer"
BRAND = "b00jd68z"
UK_URL = "https://www.bbc.co.uk/iplayer/episodes/b00jd68z/the-office"
EVIDENCE = [
    "docs/audits/stage2b/issue97-provider-reconciliation.csv#L216",
    "docs/WATCHMODE_REPAIR_READINESS_REPORT.md#L165",
]


class Command(BaseCommand):
    help = "Preview mapping 399 and its dependent observations on a disposable DB."

    def add_arguments(self, parser):
        parser.add_argument("--apply", metavar="PREVIEW_DIGEST",
                            help="Apply the previewed correction to the same disposable database.")

    def handle(self, *args, **options):
        require_disposable_database(connection)
        digest = options["apply"]
        barrier = None
        try:
            if digest is not None:
                barrier = acquire_maintenance_barrier()
                if not barrier.verified:
                    raise CommandError("Could not verify the availability maintenance lock.")
            with transaction.atomic():
                result = self.rehearse(digest)
        except MaintenanceInProgress as exc:
            raise CommandError(str(exc)) from exc
        finally:
            if barrier:
                barrier.release()
        self.stdout.write(json.dumps(result, indent=2, sort_keys=True))

    def rehearse(self, digest):
        target = reviewed_provider_series_tmdb_id(BBC, BRAND)
        if target != 2996:
            raise CommandError("Reviewed programme identity has changed.")
        mappings = ContentMapping.objects.filter(
            pk=399, provider__slug=BBC, provider_content_id=BRAND,
            source__slug=BBC, content_type=ContentType.SERIES,
        )
        if digest is not None:
            mappings = mappings.select_for_update(of=("self",))
        mapping = mappings.first()
        if mapping is None:
            raise CommandError("Expected BBC series mapping 399 for programme b00jd68z.")
        if (mapping.tmdb_id, mapping.match_method, mapping.confidence) == (
            target, MatchMethod.MANUAL, 1.0,
        ):
            return {"status": "already_corrected", "mapping_id": mapping.pk, "tmdb_id": target}
        if (mapping.tmdb_id, mapping.match_method, mapping.confidence) != (
            2316, MatchMethod.TITLE_YEAR, 0.7,
        ):
            raise CommandError("Mapping 399 differs from the historical series association.")

        impact = MappingCorrectionImpactPlanner(
            provider=BBC, provider_content_id=BRAND,
            proposed_tmdb_id=target, proposed_content_type=ContentType.SERIES,
        ).plan()
        report = impact["report"]
        native_rows = report["provider_native_identity"]["rows"]
        if mapping.content_id is not None and not any(
            row["id"] == mapping.content_id and row["content_type"] == ContentType.SERIES
            for row in native_rows
        ):
            raise CommandError("Mapping 399 links a different provider catalogue entry.")
        if report["manual_mapping_conflicts"]["has_manual_conflicts"]:
            raise CommandError("A competing manual mapping requires separate review.")
        if not Offer.objects.filter(
            pk=3504, provider_id=mapping.provider_id, provider_content_id=BRAND,
            source__slug=BBC, country__code="GB", offer_type="free", provider_url=UK_URL,
            tmdb_id=2316, content_type=ContentType.SERIES, season_number=None, episode_number=None,
        ).exists():
            raise CommandError("Parent offer 3504 differs from the recorded GB BBC observation.")

        preview = {
            "operation": "issue190/disposable-mapping-correction-v1",
            "evidence_refs": EVIDENCE,
            "database": impact["database"],
            "precondition_fingerprint": impact["precondition_fingerprint"],
            "before": report["existing_mapping"],
            "after": {"tmdb_id": target, "match_method": MatchMethod.MANUAL,
                      "confidence": 1.0, "revision": mapping.revision + 1},
            "preserved_provider_content": native_rows,
            "preserved_offers": report["associated_offers"],
            "preserved_evidence": report["associated_evidence"],
            "preserved_prices": report["associated_prices"],
        }
        preview_digest = compute_digest(preview)
        if digest is None:
            return {**preview, "digest": preview_digest, "status": "preview"}
        if digest != preview_digest:
            raise CommandError("Preview digest differs. Inspect a fresh preview.")

        mapping.match_evidence = {
            "issue": 190, "evidence_refs": EVIDENCE, "preview_digest": digest,
            "previous_mapping": preview["before"]["columns"],
        }
        mapping.tmdb_id = target
        mapping.match_method = MatchMethod.MANUAL
        mapping.confidence = 1.0
        mapping.revision += 1
        mapping.last_verified = timezone.now()
        mapping.save(update_fields=[
            "tmdb_id", "match_method", "confidence", "revision", "match_evidence",
            "last_verified", "updated_at",
        ])
        return {"status": "applied", "mapping_id": mapping.pk, "digest": digest,
                "tmdb_id": target, "revision": mapping.revision}
