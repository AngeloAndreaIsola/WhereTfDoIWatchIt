from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tracker", "0067_backfill_identity_revisions")]

    operations = [
        migrations.RemoveConstraint(
            model_name="titleavailabilitycheck",
            name="uniq_title_availability_check_scope",
        ),
        migrations.AddConstraint(
            model_name="titleavailabilitycheck",
            constraint=models.UniqueConstraint(
                fields=("movie", "identity_revision", "tmdb_id", "content_type", "country", "source"),
                name="uniq_title_availability_check_scope",
            ),
        ),
    ]
