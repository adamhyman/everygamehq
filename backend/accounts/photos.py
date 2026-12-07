"""Pictures uploaded as base64: profile pictures, and league and team photos. They're kept in the database, since
the server's disk isn't kept between deploys, and sent back as data URIs."""

import base64
import binascii

from django.db import models

# Photos are shrunk on the phone or in the browser before upload; these are ceilings, not targets.
MAX_PROFILE_PHOTO_BYTES = 300 * 1024
MAX_GROUP_PHOTO_BYTES = 600 * 1024
PHOTO_TYPES = {b'\xff\xd8\xff': 'image/jpeg', b'\x89PNG\r\n\x1a\n': 'image/png'}


class Photo(models.Model):
    image = models.BinaryField()
    content_type = models.CharField(max_length=20)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    def data_uri(self):
        return f'data:{self.content_type};base64,{base64.b64encode(bytes(self.image)).decode()}'


def read_photo(value, max_bytes):
    """{image, content_type} from a JPEG or PNG data URI or plain base64. Raises ValueError."""
    if not isinstance(value, str):
        raise ValueError('Send the photo as base64.')
    try:
        data = base64.b64decode(value.split(',', 1)[-1], validate=True)
    except (binascii.Error, ValueError):
        raise ValueError('Send the photo as base64.')
    content_type = next((t for magic, t in PHOTO_TYPES.items() if data.startswith(magic)), None)
    if content_type is None:
        raise ValueError('The photo has to be a JPEG or PNG.')
    if len(data) > max_bytes:
        raise ValueError('That photo is too big.')
    return {'image': data, 'content_type': content_type}
