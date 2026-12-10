from django.db import migrations, models

import accounts.photos


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0027_photo_files'),
    ]

    operations = [
        # The default only matters if this is undone: the pictures are copied back after the column is.
        migrations.AlterField(model_name='profilephoto', name='image', field=models.BinaryField(default=b'')),
        migrations.RemoveField(model_name='profilephoto', name='image'),
        migrations.AlterField(
            model_name='profilephoto',
            name='key',
            field=models.CharField(default=accounts.photos.new_key, editable=False, max_length=32, unique=True),
        ),
        migrations.AlterField(
            model_name='profilephoto',
            name='file',
            field=models.FileField(max_length=200, upload_to=accounts.photos.photo_path),
        ),
        # The default only matters if this is undone: the pictures are copied back after the column is.
        migrations.AlterField(model_name='pendingprofilephoto', name='image', field=models.BinaryField(default=b'')),
        migrations.RemoveField(model_name='pendingprofilephoto', name='image'),
        migrations.AlterField(
            model_name='pendingprofilephoto',
            name='key',
            field=models.CharField(default=accounts.photos.new_key, editable=False, max_length=32, unique=True),
        ),
        migrations.AlterField(
            model_name='pendingprofilephoto',
            name='file',
            field=models.FileField(max_length=200, upload_to=accounts.photos.photo_path),
        ),
    ]
