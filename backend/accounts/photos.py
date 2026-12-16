"""Profile pictures, and league and team photos. They're uploaded and made ready to show like any uploaded photo
(see gallery/photos.py), and the files are kept where uploaded photos and videos are (cloud storage, or
backend/media/ locally), each under a random key that's new with every picture. They're only sent along with what shows them, as /api/photos/<key>/, so a picture can't be looked up by
whose it is."""

import uuid

from django.core.files.base import ContentFile
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.http import FileResponse, HttpResponseRedirect
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from gallery.photos import prepare_photo

# The longest side of a saved picture, in pixels. Profile pictures are only ever shown small; a league's or team's
# photo is shown across the top of its page.
PROFILE_PHOTO_SIDE = 800
GROUP_PHOTO_SIDE = 2048
EXTENSIONS = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/gif': '.gif'}

# Links to cloud storage expire in an hour, so browsers keep where a picture is for a little less than that. A
# picture's own address never shows another picture, so browsers can keep the file itself for a day.
REDIRECT_MAX_AGE = 50 * 60
FILE_MAX_AGE = 24 * 60 * 60


def new_key():
    return uuid.uuid4().hex


def photo_path(instance, filename):
    return f'photos/{instance.key}{EXTENSIONS.get(instance.content_type, "")}'


class Photo(models.Model):
    key = models.CharField(max_length=32, unique=True, default=new_key, editable=False)
    file = models.FileField(upload_to=photo_path, max_length=200)
    content_type = models.CharField(max_length=20)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    @property
    def url(self):
        return f'/api/photos/{self.key}/'

    def read(self):
        with self.file.open('rb') as f:
            return f.read()


def photo_url(photo):
    """Where to show a photo from, or None when there isn't one."""
    return photo.url if photo else None


def read_photo(upload, max_side):
    """{image, content_type} for an uploaded photo file, with the same checks as any uploaded photo, turned upright,
    shrunk to at most max_side pixels, and without its metadata. Raises ValueError."""
    from gallery.views import MAX_PHOTO_BYTES, kind_of

    if upload is None:
        raise ValueError('Choose a photo.')
    head = upload.read(16)
    upload.seek(0)
    if (kind_of(head) or ('',))[0] != 'photo':
        raise ValueError('Upload a JPEG, PNG, GIF, WebP, AVIF, or HEIC photo.')
    if upload.size > MAX_PHOTO_BYTES:
        raise ValueError(f'That photo is too big. The limit is {MAX_PHOTO_BYTES // (1024 * 1024)} MB.')
    data, content_type, _ = prepare_photo(upload, max_side)
    return {'image': data, 'content_type': content_type}


def add_photo(model, image, content_type, **fields):
    """Saves a new picture, from read_photo's {image, content_type}, along with the rest of its fields."""
    photo = model(content_type=content_type, **fields)
    photo.file.save('photo', ContentFile(image), save=False)
    photo.save()
    return photo


def replace_photo(model, image, content_type, **owner):
    """Makes this the one picture of its owner (like user=...), in place of any they had."""
    with transaction.atomic():
        model.objects.filter(**owner).delete()
        return add_photo(model, image, content_type, **owner)


@receiver(post_delete)
def delete_file(sender, instance, **kwargs):
    # However a picture is deleted, including along with its person, league, or team, its file goes too, once
    # that's saved.
    if isinstance(instance, Photo) and instance.file:
        storage, name = instance.file.storage, instance.file.name
        transaction.on_commit(lambda: storage.delete(name))


@api_view(['GET'])
@permission_classes([AllowAny])
def photo_file(request, key):
    """The picture itself. From cloud storage this redirects to a link that expires in an hour."""
    # Every kind of picture: profile pictures, ones waiting for a parent, and league and team photos.
    found = next((p for model in Photo.__subclasses__() if (p := model.objects.filter(key=key).first())), None)
    # A youth's profile picture, or one waiting for a parent, isn't shown while they're turned off.
    if found is None or not getattr(getattr(found, 'user', None), 'can_have_profile_photo', True):
        return Response({'error': 'No such photo.'}, status=status.HTTP_404_NOT_FOUND)
    try:
        path = found.file.path
    except NotImplementedError:  # cloud storage has links, not paths on this server
        response = HttpResponseRedirect(found.file.url)
        response['Cache-Control'] = f'private, max-age={REDIRECT_MAX_AGE}'
        return response
    try:
        response = FileResponse(open(path, 'rb'), content_type=found.content_type)
    except FileNotFoundError:
        return Response({'error': 'No such photo.'}, status=status.HTTP_404_NOT_FOUND)
    response['Cache-Control'] = f'private, max-age={FILE_MAX_AGE}'
    return response


def moved_to_storage(app_label, model_name):
    """For the migrations that moved pictures out of the database: copies each one's image into a file, or back."""

    def forward(apps, schema_editor):
        for photo in apps.get_model(app_label, model_name).objects.all():
            photo.key = new_key()
            photo.file.save('photo', ContentFile(bytes(photo.image)), save=False)
            photo.save()

    def backward(apps, schema_editor):
        for photo in apps.get_model(app_label, model_name).objects.all():
            with photo.file.open('rb') as f:
                photo.image = f.read()
            photo.save()

    from django.db.migrations import RunPython

    return RunPython(forward, backward)
