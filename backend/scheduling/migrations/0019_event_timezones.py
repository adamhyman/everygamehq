from django.db import migrations

DEFAULT_TIMEZONE = 'America/Los_Angeles'


def give_events_their_zone(apps, schema_editor):
    """Events that followed their organization's or coach's time zone keep the one they're in now."""
    CoachEvent = apps.get_model('scheduling', 'CoachEvent')
    CoachSchedule = apps.get_model('scheduling', 'CoachSchedule')
    coaching = {}
    for event in CoachEvent.objects.filter(timezone='').select_related('organization', 'coach'):
        if event.organization_id:
            event.timezone = event.organization.timezone
        else:
            if event.coach_id not in coaching:
                saved = CoachSchedule.objects.filter(coach_id=event.coach_id).values_list('timezone', flat=True).first()
                coaching[event.coach_id] = saved or event.coach.timezone or DEFAULT_TIMEZONE
            event.timezone = coaching[event.coach_id]
        event.save(update_fields=['timezone'])


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0018_location_map_point'),
    ]

    operations = [
        migrations.RunPython(give_events_their_zone, migrations.RunPython.noop),
    ]
