from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('scheduling', '0017_travel_estimates'),
    ]

    operations = [
        migrations.AddField(
            model_name='coachlocation',
            name='latitude',
            field=models.FloatField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='coachlocation',
            name='longitude',
            field=models.FloatField(blank=True, null=True),
        ),
    ]
