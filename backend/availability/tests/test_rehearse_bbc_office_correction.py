import json
import os
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.test import TestCase
from django.utils import timezone

from availability.domain.enums import AvailabilityEvidence
from availability.models import ContentMapping, Offer, OfferEvidence, OfferPrice, ProviderContent
from availability.services.reconciliation import AvailabilityReconciliationService
from availability.tests.test_remediate_mapping_audit import seed_world


COMMAND = "rehearse_bbc_office_correction"
UK_URL = "https://www.bbc.co.uk/iplayer/episodes/b00jd68z/the-office"


class BBCOfficeCorrectionTests(TestCase):
    def setUp(self):
        self.world = seed_world()
        Offer.objects.filter(pk=3504).update(provider_url=UK_URL)
        episode = self.world["offers"][3506]
        observation = dict(
            source=episode.source, provider_slug=episode.provider.slug,
            country_code="GB", content_type="episode", season_number=1, episode_number=1,
            tmdb_id=2316, offer_type="free", provider_content_id="b00jd68z",
            offer_identity=episode.identity,
        )
        self.evidence = OfferEvidence.objects.create(pk=91000, **observation)
        self.price = OfferPrice.objects.create(pk=91000, **observation, currency="GBP", amount="0.00")

    def command(self, *args):
        stdout = StringIO()
        call_command(COMMAND, *args, stdout=stdout)
        return json.loads(stdout.getvalue())

    def preserved_rows(self):
        rows = [list(model.objects.order_by("pk").values()) for model in
                (ProviderContent, Offer, OfferEvidence, OfferPrice)]
        return rows + [list(ContentMapping.objects.exclude(pk=399).order_by("pk").values())]

    def test_preview_apply_and_repeat_preserve_all_observations(self):
        preserved = self.preserved_rows()
        old = ContentMapping.objects.get(pk=399)
        old.match_evidence = {"legacy": "fixture evidence"}
        old.save()
        preview = self.command()
        self.assertEqual(preview, self.command())
        self.assertEqual(preview["status"], "preview")
        self.assertEqual([o["id"] for o in preview["preserved_offers"]], list(range(3504, 3519)))
        self.assertEqual([r["id"] for r in preview["preserved_evidence"]], [self.evidence.pk])
        self.assertEqual([r["id"] for r in preview["preserved_prices"]], [self.price.pk])
        self.assertEqual(ContentMapping.objects.get(pk=399).updated_at, old.updated_at)
        self.assertEqual(self.preserved_rows(), preserved)

        self.assertEqual(self.command("--apply", preview["digest"])["status"], "applied")
        corrected = ContentMapping.objects.get(pk=399)
        self.assertEqual((corrected.tmdb_id, corrected.match_method, corrected.confidence,
                          corrected.revision), (2996, "manual", 1.0, old.revision + 1))
        self.assertEqual(corrected.content_id, old.content_id)
        self.assertEqual(corrected.match_evidence["previous_mapping"], preview["before"]["columns"])
        self.assertEqual(corrected.match_evidence["preview_digest"], preview["digest"])
        self.assertEqual(self.command("--apply", preview["digest"])["status"], "already_corrected")
        self.assertEqual(ContentMapping.objects.get(pk=399).updated_at, corrected.updated_at)
        self.assertEqual(self.preserved_rows(), preserved)

    def test_changed_descendant_price_or_evidence_invalidates_review(self):
        digest = self.command()["digest"]
        for row, changes in (
            (self.price, {"amount": 1}),
            (self.evidence, {"is_present": False}),
            (self.world["offers"][3518], {"provider_url": "https://example.test/changed"}),
        ):
            with self.subTest(model=type(row).__name__):
                type(row).objects.filter(pk=row.pk).update(**changes)
                with self.assertRaisesMessage(CommandError, "Preview digest differs"):
                    self.command("--apply", digest)
                self.assertEqual(ContentMapping.objects.get(pk=399).tmdb_id, 2316)
                digest = self.command()["digest"]

    def test_refuses_different_parent_mapping_and_manual_conflict(self):
        digest = self.command()["digest"]
        Offer.objects.filter(pk=3504).update(provider_url="https://example.test/other")
        with self.assertRaisesMessage(CommandError, "Parent offer 3504"):
            self.command("--apply", digest)
        Offer.objects.filter(pk=3504).update(provider_url=UK_URL)
        ContentMapping.objects.filter(pk=400).update(
            tmdb_id=2996, content_type="series", match_method="manual",
        )
        with self.assertRaisesMessage(CommandError, "competing manual"):
            self.command("--apply", digest)
        ContentMapping.objects.filter(pk=399).update(match_method="external_id")
        with self.assertRaisesMessage(CommandError, "differs from the historical"):
            self.command("--apply", digest)
        self.assertEqual(ContentMapping.objects.get(pk=399).tmdb_id, 2316)

    def test_preview_and_apply_require_disposable_database(self):
        with patch.dict(os.environ, {"WTDWI_DISPOSABLE_TEST_DB": "0"}):
            for arguments in ((), ("--apply", "sha256:any")):
                with self.subTest(arguments=arguments), self.assertRaisesMessage(CommandError, "disposable"):
                    self.command(*arguments)

    def test_corrected_mapping_never_relabels_source_history_for_either_edition(self):
        self.command("--apply", self.command()["digest"])
        now = timezone.now()
        service = AvailabilityReconciliationService()
        control_ids = iter(range(91001, 91007))
        for scope, season, episode in (("series", None, None), ("season", 2, None), ("episode", 2, 6)):
            query = dict(content_types=(scope,), country="GB", season_number=season, episode_number=episode)
            for tmdb_id in (2316, 2996):
                self.assertEqual(service.reconcile(tmdb_id=tmdb_id, now=now, **query).offers, ())
            for tmdb_id, pid in ((2996, "b00jd68z"), (2316, "synthetic-us-brand")):
                offer = Offer.objects.create(
                    pk=next(control_ids),
                    provider=self.world["providers"]["bbc"], source=self.world["sources"]["bbc"],
                    country=self.world["countries"]["gb"], offer_type="free", tmdb_id=tmdb_id,
                    provider_content_id=pid, provider_url=f"https://example.test/{pid}/{scope}",
                    content_type=scope, season_number=season, episode_number=episode, last_seen=now,
                )
                for age, expected in ((0, AvailabilityEvidence.VERIFIED), (3, AvailabilityEvidence.STALE)):
                    with self.subTest(scope=scope, tmdb_id=tmdb_id, age=age):
                        result = service.reconcile(tmdb_id=tmdb_id, now=now + timedelta(days=age), **query)
                        self.assertEqual([(o.offer_ids, o.evidence) for o in result.offers],
                                         [((offer.pk,), expected)])
