import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('organizations', '0001_organizations'),
        ('scheduling', '0014_canceled_events'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='coachevent',
            name='organization',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='events', to='organizations.organization'),
        ),
        migrations.AddField(
            model_name='coachevent',
            name='other_coaches',
            field=models.ManyToManyField(blank=True, related_name='coaching_events_helped', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='coachlocation',
            name='organization',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='locations', to='organizations.organization'),
        ),
        migrations.AlterField(
            model_name='coachlocation',
            name='coach',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='coaching_locations', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddConstraint(
            model_name='coachlocation',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('coach__isnull', False), ('organization__isnull', True)), models.Q(('coach__isnull', True), ('organization__isnull', False)), _connector='OR'), name='location_has_one_owner'),
        ),
    ]
