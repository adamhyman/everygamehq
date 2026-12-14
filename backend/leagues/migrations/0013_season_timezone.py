from django.db import migrations, models


def from_organizations(apps, schema_editor):
    """Each season keeps the time zone its sign-up times were in until now: its league's organization's."""
    Season = apps.get_model('leagues', 'Season')
    for season in Season.objects.select_related('league__organization'):
        season.timezone = season.league.organization.timezone
        season.save(update_fields=['timezone'])


class Migration(migrations.Migration):
    dependencies = [
        ('leagues', '0012_registration_opens_at'),
        ('organizations', '0001_organizations'),
    ]

    operations = [
        migrations.AddField(
            model_name='season',
            name='timezone',
            field=models.CharField(default='America/Los_Angeles', max_length=64),
        ),
        migrations.RunPython(from_organizations, migrations.RunPython.noop),
    ]
