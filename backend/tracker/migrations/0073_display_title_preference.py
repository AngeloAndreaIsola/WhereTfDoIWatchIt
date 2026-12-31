from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('tracker', '0072_catalogue_source_work')]
    operations = [
        migrations.AddField(
            model_name='movie', name='original_title',
            field=models.CharField(blank=True, default='', editable=False, max_length=255),
        ),
        migrations.AddField(
            model_name='movie', name='original_language',
            field=models.CharField(blank=True, default='', editable=False, max_length=16),
        ),
        migrations.AddField(
            model_name='movie', name='english_title',
            field=models.CharField(blank=True, default='', editable=False, max_length=255),
        ),
        migrations.AddField(
            model_name='movie', name='translated_titles',
            field=models.JSONField(
                blank=True, default=dict, editable=False,
                help_text='Non-empty titles by locale, e.g. {"it-IT": "..."}.',
            ),
        ),
        migrations.AddField(
            model_name='movie', name='titles_fetched_at',
            field=models.DateTimeField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name='preference', name='title_mode',
            field=models.CharField(
                choices=[('english', 'English'), ('original', 'Original'), ('local', 'Local')],
                default='english', max_length=10,
            ),
        ),
        migrations.AddField(
            model_name='preference', name='title_locale',
            field=models.CharField(
                default='en-US', max_length=5,
                help_text='Locale of the titles shown in local mode, e.g. it-IT.',
            ),
        ),
    ]
