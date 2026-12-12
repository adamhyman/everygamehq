import django.db.models.deletion
from django.db import migrations, models


def give_leagues_organizations(apps, schema_editor):
    """Each league that already exists gets an organization of its own, with the same name, run by the league's
    admins. Its admins choose the organization's link name later."""
    League = apps.get_model('leagues', 'League')
    Organization = apps.get_model('organizations', 'Organization')
    OrganizationStaff = apps.get_model('organizations', 'OrganizationStaff')
    for league in League.objects.filter(organization__isnull=True):
        organization = Organization.objects.create(name=league.name)
        league.organization = organization
        league.save(update_fields=['organization'])
        OrganizationStaff.objects.bulk_create(
            OrganizationStaff(organization=organization, user=user, role='admin') for user in league.admins.all()
        )


class Migration(migrations.Migration):
    dependencies = [
        ('leagues', '0008_photos_out_of_database'),
        ('organizations', '0001_organizations'),
    ]

    operations = [
        migrations.AddField(
            model_name='league',
            name='organization',
            field=models.ForeignKey(
                null=True, on_delete=django.db.models.deletion.PROTECT, related_name='leagues',
                to='organizations.organization',
            ),
        ),
        # Undoing it leaves the organizations; they're removed along with their table.
        migrations.RunPython(give_leagues_organizations, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='league',
            name='organization',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, related_name='leagues', to='organizations.organization',
            ),
        ),
    ]
