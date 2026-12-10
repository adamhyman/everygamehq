from django.db import migrations, models

import accounts.photos


class Migration(migrations.Migration):
    """Pictures move from the database to where uploaded photos and videos are kept."""

    dependencies = [
        ('leagues', '0006_members_see'),
        ('accounts', '0027_photo_files'),
    ]

    operations = [
        migrations.AddField(model_name='leaguephoto', name='key', field=models.CharField(max_length=32, null=True)),
        migrations.AddField(
            model_name='leaguephoto',
            name='file',
            field=models.FileField(default='', max_length=200, upload_to=accounts.photos.photo_path),
        ),
        accounts.photos.moved_to_storage('leagues', 'leaguephoto'),
    ]
