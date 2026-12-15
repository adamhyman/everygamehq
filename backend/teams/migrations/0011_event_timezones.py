from django.db import migrations


def give_events_their_zone(apps, schema_editor):
    """Events that followed their team's time zone keep the one they're in now."""
    TeamEvent = apps.get_model('teams', 'TeamEvent')
    for event in TeamEvent.objects.filter(timezone='').select_related('team'):
        event.timezone = event.team.timezone
        event.save(update_fields=['timezone'])


class Migration(migrations.Migration):

    dependencies = [
        ('teams', '0010_team_organization'),
    ]

    operations = [
        migrations.RunPython(give_events_their_zone, migrations.RunPython.noop),
    ]
