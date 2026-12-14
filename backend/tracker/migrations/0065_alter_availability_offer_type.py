# Generated manually for issue #103 (additive offer_type choices).

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("tracker", "0064_market_entitlements"),
    ]

    operations = [
        migrations.AlterField(
            model_name="availability",
            name="offer_type",
            field=models.CharField(
                choices=[
                    ("subscription", "Subscription"),
                    ("free", "Free"),
                    ("free_with_ads", "Free with ads"),
                    ("rent", "Rent"),
                    ("buy", "Buy"),
                    ("addon", "Addon"),
                    ("unknown", "Unknown"),
                ],
                max_length=20,
            ),
        ),
    ]
