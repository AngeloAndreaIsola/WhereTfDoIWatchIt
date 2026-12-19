from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tracker", "0068_title_check_revision_scope")]

    operations = [
        migrations.RemoveConstraint(
            model_name="refreshrequest",
            name="uniq_refreshrequest_pending_movie_source_country",
        ),
        migrations.AddConstraint(
            model_name="refreshrequest",
            constraint=models.UniqueConstraint(
                fields=("movie", "identity_revision", "source", "country"),
                condition=models.Q(status="pending"),
                name="uniq_refreshrequest_pending_movie_source_country",
            ),
        ),
    ]
