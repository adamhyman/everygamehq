from django.db import migrations, models

import accounts.photos


class Migration(migrations.Migration):
    dependencies = [
        ('teams', '0007_photo_files'),
    ]

    operations = [
        # The default only matters if this is undone: the pictures are copied back after the column is.
        migrations.AlterField(model_name='teamphoto', name='image', field=models.BinaryField(default=b'')),
        migrations.RemoveField(model_name='teamphoto', name='image'),
        migrations.AlterField(
            model_name='teamphoto',
            name='key',
            field=models.CharField(default=accounts.photos.new_key, editable=False, max_length=32, unique=True),
        ),
        migrations.AlterField(
            model_name='teamphoto',
            name='file',
            field=models.FileField(max_length=200, upload_to=accounts.photos.photo_path),
        ),
    ]
