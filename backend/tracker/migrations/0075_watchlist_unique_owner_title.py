from django.db import migrations, models
from django.db.models import Count


def refuse_duplicates(apps, schema_editor, *, fields, direction):
    """Stop before any change when rows break the constraint about to be added."""
    schema_editor.execute("LOCK TABLE tracker_watchlistitem IN SHARE ROW EXCLUSIVE MODE")
    rows = apps.get_model("tracker", "WatchlistItem").objects.using(schema_editor.connection.alias)
    groups = rows.order_by().values(*fields).annotate(total=Count("pk")).filter(total__gt=1)
    count = groups.count()
    if count:
        examples = [tuple(group[name] for name in fields) for group in groups.order_by(*fields)[:20]]
        raise RuntimeError(
            f"0075 {direction} refused, nothing changed: {count} groups share {fields}; {examples}. "
            "See docs/audits/watchlist_membership_reconciliation.md"
        )


def forwards(apps, schema_editor):
    refuse_duplicates(apps, schema_editor, fields=("user_id", "movie_id"), direction="forward")


def backwards(apps, schema_editor):
    refuse_duplicates(apps, schema_editor, fields=("movie_id", "source"), direction="reverse")


class Migration(migrations.Migration):
    """One membership per owner and title (#96). Changes no rows."""

    dependencies = [("tracker", "0074_watchlist_find")]
    atomic = True
    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="watchlistitem",
            constraint=models.UniqueConstraint(
                fields=("user_id", "movie"), name="uniq_watchlistitem_user_movie",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="watchlistitem", name="uniq_watchlistitem_movie_source",
        ),
        # Reversing runs bottom to top, so this check comes first.
        migrations.RunPython(migrations.RunPython.noop, backwards),
    ]
