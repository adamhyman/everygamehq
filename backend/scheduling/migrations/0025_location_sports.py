import scheduling.models
from django.db import migrations, models


def copy_sports(apps, schema_editor):
    """Each location's sport becomes its list of sports, and each event's sport is its location's."""
    CoachLocation = apps.get_model('scheduling', 'CoachLocation')
    CoachEvent = apps.get_model('scheduling', 'CoachEvent')
    for location in CoachLocation.objects.all():
        location.sports = [location.sport]
        location.save(update_fields=['sports'])
        CoachEvent.objects.filter(location=location).update(sport=location.sport)


def copy_back(apps, schema_editor):
    CoachLocation = apps.get_model('scheduling', 'CoachLocation')
    for location in CoachLocation.objects.all():
        location.sport = location.sports[0]
        location.save(update_fields=['sport'])


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0024_signup_paid'),
    ]

    operations = [
        migrations.AddField(
            model_name='coachevent',
            name='sport',
            field=models.CharField(default='basketball', max_length=20),
        ),
        migrations.AddField(
            model_name='coachlocation',
            name='sports',
            field=models.JSONField(default=scheduling.models.default_sports),
        ),
        migrations.RunPython(copy_sports, copy_back),
        migrations.RemoveField(
            model_name='coachlocation',
            name='sport',
        ),
    ]
