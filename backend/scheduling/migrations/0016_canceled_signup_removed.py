from django.db import migrations, models
from django.db.models import F


def mark_removed(apps, schema_editor):
    """Spots canceled before this were removed when the event's coach canceled someone else's sign-up."""
    CanceledSignup = apps.get_model('scheduling', 'CanceledSignup')
    CanceledSignup.objects.filter(canceled_by=F('event__coach')).exclude(canceled_by=F('person')).exclude(
        canceled_by=F('signed_up_by')
    ).update(removed=True)


class Migration(migrations.Migration):
    dependencies = [
        ('scheduling', '0015_organization_events'),
    ]

    operations = [
        migrations.AddField(
            model_name='canceledsignup',
            name='removed',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_removed, migrations.RunPython.noop),
    ]
