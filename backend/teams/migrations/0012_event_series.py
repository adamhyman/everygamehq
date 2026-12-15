import django.db.models.deletion
from django.db import migrations, models


def to_series(apps, schema_editor):
    """Events added to repeat weekly shared a key. Each such group becomes a series, every week on its first date's
    weekday, through its last date."""
    TeamEvent = apps.get_model('teams', 'TeamEvent')
    EventSeries = apps.get_model('scheduling', 'EventSeries')
    for key in TeamEvent.objects.exclude(series_key=None).values_list('series_key', flat=True).distinct():
        events = TeamEvent.objects.filter(series_key=key).order_by('date')
        first, last = events.first().date, events.last().date
        series = EventSeries.objects.create(every='week', weekdays=[first.weekday()], until=last)
        events.update(series=series)


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0020_event_series'),
        ('teams', '0011_event_timezones'),
    ]

    operations = [
        migrations.RenameField(model_name='teamevent', old_name='series', new_name='series_key'),
        migrations.AddField(
            model_name='teamevent',
            name='series',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='team_events', to='scheduling.eventseries'),
        ),
        migrations.RunPython(to_series, migrations.RunPython.noop),
        migrations.RemoveField(model_name='teamevent', name='series_key'),
    ]
