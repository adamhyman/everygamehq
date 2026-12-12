"""Organizations, like a club or a rec department: the group behind leagues, events such as camps and clinics, and
teams outside any league. Every league belongs to one. A coach working on their own doesn't need one."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction

from accounts.models import DEFAULT_TIMEZONE, link_name_taken, normalize_link_name
from accounts.photos import Photo


class Organization(models.Model):
    name = models.CharField(max_length=120)
    # Its page on the website is /org/<slug>. Same rules as usernames. Optional, since organizations made for
    # leagues that already existed don't have one until their admins choose it.
    slug = models.CharField(max_length=30, unique=True, null=True, blank=True)
    description = models.TextField(blank=True)
    # Where it is, like America/Denver: the time zone of its events, unless one is somewhere else.
    timezone = models.CharField(max_length=64, default=DEFAULT_TIMEZONE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name

    def clean(self):
        try:
            self.slug = normalize_link_name(self.slug, 'Link names')
        except ValidationError as e:
            raise ValidationError({'slug': e.messages})
        if link_name_taken(self.slug, exclude=self):
            raise ValidationError({'slug': 'That link name is taken.'})

    def save(self, *args, **kwargs):
        # A renamed organization keeps its old link name, so links already shared still find it.
        old = Organization.objects.filter(pk=self.pk).values_list('slug', flat=True).first() if self.pk else None
        with transaction.atomic():
            super().save(*args, **kwargs)
            if old and old != self.slug:
                OldOrganizationLink.objects.get_or_create(slug=old, defaults={'organization': self})
            if self.slug:
                OldOrganizationLink.objects.filter(organization=self, slug=self.slug).delete()

    def is_admin(self, user):
        return self.staff.filter(user=user, role=OrganizationStaff.Role.ADMIN).exists()

    def is_staff(self, user):
        return self.staff.filter(user=user).exists()


class OrganizationPhoto(Photo):
    """The photo at the top of an organization's page, chosen by its admins."""

    organization = models.OneToOneField(Organization, on_delete=models.CASCADE, related_name='photo')

    def __str__(self):
        return f'Photo of {self.organization}'


class OldOrganizationLink(models.Model):
    """A link name an organization used before it was renamed. /org/<old name> still goes to it, and nobody else can
    take the name."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='old_links')
    slug = models.CharField(max_length=30, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.slug


class OrganizationStaff(models.Model):
    """Someone who works for an organization. Admins run all of it: its page, staff, leagues, events, and teams.
    Coaches can run its events and coach its teams."""

    class Role(models.TextChoices):
        ADMIN = 'admin', 'Admin'
        COACH = 'coach', 'Coach'

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='staff')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='organization_staff')
    role = models.CharField(max_length=10, choices=Role.choices)
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['role', 'created_at']
        constraints = [models.UniqueConstraint(fields=['organization', 'user'], name='one_staff_role_per_organization')]

    def __str__(self):
        return f'{self.user} ({self.get_role_display()}) of {self.organization}'
