from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('leagues', '0011_piano'),
    ]

    operations = [
        migrations.AddField(
            model_name='season',
            name='registration_opens_at',
            field=models.PositiveSmallIntegerField(blank=True, null=True),
        ),
    ]
