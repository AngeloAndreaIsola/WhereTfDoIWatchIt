"""Seed Notte as a reviewed transport intermediary Source.

Notte carries requests to the JustWatch destination; it never becomes the
provenance of an Offer. The forward migration marks only the row it creates so
reverse can delete exactly that row and leave a pre-existing Source untouched.
"""

from django.db import migrations

SEED_MARKER = "__seeded_by"
SEED_VALUE = "availability.0021_seed_notte_intermediary_source"


def seed_notte_source(apps, schema_editor):
    Source = apps.get_model("availability", "Source")
    _, created = Source.objects.get_or_create(
        slug="notte",
        defaults={
            "name": "Notte",
            "type": "api",  # SourceType.API
            "enabled": True,
            "configuration": {SEED_MARKER: SEED_VALUE},
        },
    )
    if not created:
        # A pre-existing row is operator-owned; never mark or reverse it.
        return


def remove_notte_source(apps, schema_editor):
    Source = apps.get_model("availability", "Source")
    Source.objects.filter(
        slug="notte", configuration__contains={SEED_MARKER: SEED_VALUE}
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("availability", "0020_merge_stage_d_offerprice_variants"),
    ]

    operations = [
        migrations.RunPython(seed_notte_source, remove_notte_source),
    ]
