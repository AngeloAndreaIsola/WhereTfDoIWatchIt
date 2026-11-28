"""Seed Notte as a reviewed transport intermediary Source.

Notte carries requests to the JustWatch destination; it never becomes the
provenance of an Offer. The row is enabled but carries an empty configuration
until the self-issued observed receipt is provisioned by command.
"""

from django.db import migrations


def seed_notte_source(apps, schema_editor):
    Source = apps.get_model("availability", "Source")
    Source.objects.get_or_create(
        slug="notte",
        defaults={
            "name": "Notte",
            "type": "api",  # SourceType.API
            "enabled": True,
            "configuration": {},
        },
    )


def remove_notte_source(apps, schema_editor):
    Source = apps.get_model("availability", "Source")
    Source.objects.filter(slug="notte").delete()


class Migration(migrations.Migration):

    dependencies = [
        ("availability", "0020_merge_stage_d_offerprice_variants"),
    ]

    operations = [
        migrations.RunPython(seed_notte_source, remove_notte_source),
    ]
