from django.db import migrations, models

import accounts.photos


class Migration(migrations.Migration):
    dependencies = [
        ('leagues', '0007_photo_files'),
    ]

    operations = [
        # The default only matters if this is undone: the pictures are copied back after the column is.
        migrations.AlterField(model_name='leaguephoto', name='image', field=models.BinaryField(default=b'')),
        migrations.RemoveField(model_name='leaguephoto', name='image'),
        migrations.AlterField(
            model_name='leaguephoto',
            name='key',
            field=models.CharField(default=accounts.photos.new_key, editable=False, max_length=32, unique=True),
        ),
        migrations.AlterField(
            model_name='leaguephoto',
            name='file',
            field=models.FileField(max_length=200, upload_to=accounts.photos.photo_path),
        ),
    ]
