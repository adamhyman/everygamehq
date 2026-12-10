from django.db import migrations, models

import accounts.photos


class Migration(migrations.Migration):
    """Pictures move from the database to where uploaded photos and videos are kept."""

    dependencies = [
        ('accounts', '0026_timezones'),
    ]

    operations = [
        migrations.AddField(model_name='profilephoto', name='key', field=models.CharField(max_length=32, null=True)),
        migrations.AddField(
            model_name='profilephoto',
            name='file',
            field=models.FileField(default='', max_length=200, upload_to=accounts.photos.photo_path),
        ),
        migrations.AddField(model_name='pendingprofilephoto', name='key', field=models.CharField(max_length=32, null=True)),
        migrations.AddField(
            model_name='pendingprofilephoto',
            name='file',
            field=models.FileField(default='', max_length=200, upload_to=accounts.photos.photo_path),
        ),
        accounts.photos.moved_to_storage('accounts', 'profilephoto'),
        accounts.photos.moved_to_storage('accounts', 'pendingprofilephoto'),
    ]
