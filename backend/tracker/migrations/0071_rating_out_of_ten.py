from django.db import migrations
from django.db.models import F


def rescale(apps, schema_editor, *, reverse):
    schema_editor.execute(
        "LOCK TABLE tracker_usermoviedata, tracker_moviewatchevent IN SHARE ROW EXCLUSIVE MODE"
    )
    errors = []
    tables = []
    for name in ("UserMovieData", "MovieWatchEvent"):
        model = apps.get_model("tracker", name)
        rated = model.objects.using(schema_editor.connection.alias).filter(rating__isnull=False)
        tables.append(rated)
        if reverse:
            invalid = rated.exclude(rating__range=(1, 10))
        else:
            invalid = rated.exclude(rating__in=[i / 2 for i in range(1, 11)])
        count = invalid.count()
        if count:
            keys = list(invalid.order_by("pk").values_list("pk", flat=True)[:20])
            errors.append(f"{name}: {count} invalid ratings; PKs {keys}")
    if errors:
        direction = "reverse" if reverse else "forward"
        raise RuntimeError(
            f"0071 {direction} refused, no ratings changed: {'; '.join(errors)}. "
            "See docs/LETTERBOXD_IMPORT.md"
        )

    for rated in tables:
        rated.update(rating=F("rating") / 2 if reverse else F("rating") * 2)


def forwards(apps, schema_editor):
    rescale(apps, schema_editor, reverse=False)


def backwards(apps, schema_editor):
    rescale(apps, schema_editor, reverse=True)


class Migration(migrations.Migration):
    dependencies = [("tracker", "0070_title_refresh_attempt")]
    atomic = True
    operations = [migrations.RunPython(forwards, backwards)]
