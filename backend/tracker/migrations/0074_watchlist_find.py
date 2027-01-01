from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("tracker", "0073_display_title_preference")]
    operations = [
        migrations.CreateModel(
            name="WatchlistFind",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_id", models.IntegerField()),
                ("content_type", models.CharField(max_length=10)),
                ("tmdb_id", models.IntegerField()),
                ("first_checked_at", models.DateTimeField()),
                ("found_at", models.DateTimeField(blank=True, null=True)),
                ("notify", models.BooleanField(default=False)),
                ("title", models.TextField(blank=True)),
                ("poster_path", models.CharField(blank=True, max_length=255)),
                ("provider_slug", models.CharField(blank=True, max_length=255)),
                ("provider_name", models.TextField(blank=True)),
                ("country", models.CharField(blank=True, max_length=2)),
                ("access_type", models.CharField(blank=True, max_length=64)),
                ("needs_vpn", models.BooleanField(default=False)),
                ("read_at", models.DateTimeField(blank=True, null=True)),
                ("dismissed_at", models.DateTimeField(blank=True, null=True)),
            ],
            options={
                "indexes": [models.Index(fields=["user_id", "notify", "dismissed_at"], name="watchlist_find_list")],
                "constraints": [models.UniqueConstraint(
                    fields=("user_id", "content_type", "tmdb_id"), name="uniq_watchlist_find_title",
                )],
            },
        ),
    ]
