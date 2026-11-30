from django.db import migrations

OWNER = 'owner'


def backfill_owner_membership(apps, schema_editor):
    """Existing projects created outside the app may lack an owner membership."""
    Project = apps.get_model('core', 'Project')
    Membership = apps.get_model('core', 'Membership')

    for project in Project.objects.exclude(owner=None):
        membership, created = Membership.objects.get_or_create(
            project=project,
            user=project.owner,
            defaults={'role': OWNER},
        )
        if not created and membership.role != OWNER:
            membership.role = OWNER
            membership.save(update_fields=['role'])


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0003_emailotp'),
    ]

    operations = [
        migrations.RunPython(backfill_owner_membership, migrations.RunPython.noop),
    ]
