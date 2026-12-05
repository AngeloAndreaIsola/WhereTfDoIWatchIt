from datetime import timedelta

from django.db import migrations, models
from django.db.models import F


def preserve_legacy_diagnostic_window(apps, schema_editor):
    budget = apps.get_model("availability", "JustWatchRequestBudget")
    rows = budget.objects.using(schema_editor.connection.alias).filter(
        evidence_reference="local-dev:justwatch-nl",
        last_reserved_at__isnull=False,
    )
    rows.filter(attempts=1).update(diagnostic_started_at=F("last_reserved_at"))
    # Multiple historical reservations only retained the last timestamp.
    # Close those windows without renewing them or clearing prior accounting.
    rows.exclude(attempts=1).update(diagnostic_started_at=F("last_reserved_at") - timedelta(hours=12))


class Migration(migrations.Migration):
    dependencies = [("availability", "0020_merge_stage_d_offerprice_variants")]
    operations = [
        migrations.AddField(
            model_name="justwatchrequestbudget",
            name="diagnostic_started_at",
            field=models.DateTimeField(editable=False, null=True),
        ),
        migrations.RunPython(preserve_legacy_diagnostic_window, migrations.RunPython.noop),
    ]
