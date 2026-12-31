from django.db import migrations, models
from django.utils import timezone


def identity():
    return models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')


class Migration(migrations.Migration):
    dependencies = [('tracker', '0071_rating_out_of_ten')]
    operations = [
        migrations.AlterField(
            model_name='cataloguerefreshrequest', name='status',
            field=models.CharField(max_length=12, db_index=True, default='pending', choices=[
                ('moved', 'Moved'), ('pending', 'Pending'), ('done', 'Done'), ('failed', 'Failed'),
            ]),
        ),
        migrations.CreateModel(
            name='CatalogueSourceWork', fields=[
                ('id', identity()),
                ('source', models.CharField(max_length=50)),
                ('status', models.CharField(default='pending', max_length=12)),
                ('requested_at', models.DateTimeField(default=timezone.now)),
                ('started_at', models.DateTimeField(null=True)),
                ('completed_at', models.DateTimeField(null=True)),
                ('attempts', models.PositiveSmallIntegerField(default=0)),
                ('claim_token', models.UUIDField(null=True)),
                ('lease_expires_at', models.DateTimeField(null=True)),
                ('last_error', models.TextField(blank=True, default='')),
            ], options={'constraints': [
                models.UniqueConstraint(fields=['source'], condition=models.Q(status__in=['pending', 'running']),
                                        name='uniq_catalogue_work_active_source'),
                models.CheckConstraint(condition=(
                    models.Q(status='running', claim_token__isnull=False, lease_expires_at__isnull=False)
                    | models.Q(status__in=['pending', 'done', 'failed'], claim_token__isnull=True,
                               lease_expires_at__isnull=True)
                ), name='catalogue_work_claim_matches_status'),
                models.CheckConstraint(condition=(
                    models.Q(status__in=['pending', 'running'], completed_at__isnull=True)
                    | models.Q(status__in=['done', 'failed'], completed_at__isnull=False)
                ), name='catalogue_work_completion_matches_status'),
            ]},
        ),
        migrations.CreateModel(
            name='CatalogueWorkRequester', fields=[
                ('id', identity()),
                ('work', models.ForeignKey(on_delete=models.CASCADE, to='tracker.cataloguesourcework')),
                ('availability_refresh', models.ForeignKey(on_delete=models.CASCADE, to='tracker.availabilityrefresh')),
            ], options={'constraints': [
                models.UniqueConstraint(fields=['work', 'availability_refresh'], name='uniq_catalogue_work_requester'),
            ]},
        ),
    ]
