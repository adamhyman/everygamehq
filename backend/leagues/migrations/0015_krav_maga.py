from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('leagues', '0014_karate'),
    ]

    operations = [
        migrations.AlterField(
            model_name='league',
            name='sport',
            field=models.CharField(choices=[('basketball', 'Basketball'), ('soccer', 'Soccer'), ('piano', 'Piano'), ('karate', 'Karate'), ('krav_maga', 'Krav Maga')], default='basketball', max_length=20),
        ),
    ]
