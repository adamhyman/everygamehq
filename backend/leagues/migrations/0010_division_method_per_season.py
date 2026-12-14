from django.db import migrations, models

METHODS = [('age', 'Age on a cutoff date'), ('birth_year', 'Birth year'), ('grade', 'School grade')]


def copy_to_seasons(apps, schema_editor):
    """Each season divides players the way its league did."""
    Season = apps.get_model('leagues', 'Season')
    for season in Season.objects.select_related('league'):
        season.division_method = season.league.division_method
        season.save(update_fields=['division_method'])


def copy_to_leagues(apps, schema_editor):
    """Undoing it: each league goes back to the way its latest season divides players."""
    League = apps.get_model('leagues', 'League')
    for league in League.objects.all():
        latest = league.seasons.order_by('-start_date', '-id').first()
        if latest:
            league.division_method = latest.division_method
            league.save(update_fields=['division_method'])


class Migration(migrations.Migration):
    dependencies = [
        ('leagues', '0009_league_organization'),
    ]

    operations = [
        migrations.AddField(
            model_name='season',
            name='division_method',
            field=models.CharField(choices=METHODS, default='age', max_length=20),
        ),
        migrations.RunPython(copy_to_seasons, copy_to_leagues),
        migrations.RemoveField(model_name='league', name='division_method'),
    ]
