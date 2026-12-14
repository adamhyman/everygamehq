from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('leagues', '0010_division_method_per_season'),
    ]

    operations = [
        migrations.AlterField(
            model_name='league',
            name='sport',
            field=models.CharField(choices=[('basketball', 'Basketball'), ('soccer', 'Soccer'), ('piano', 'Piano')], default='basketball', max_length=20),
        ),
    ]
