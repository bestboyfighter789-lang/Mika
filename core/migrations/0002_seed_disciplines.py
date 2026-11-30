from django.db import migrations

DISCIPLINES = [
    ('Design', 'design', 'green', 0),
    ('Research', 'research', 'pink', 1),
    ('Content', 'content', 'yellow', 2),
    ('Development', 'development', 'blue', 3),
]


def seed(apps, schema_editor):
    Discipline = apps.get_model('core', 'Discipline')
    for name, slug, color, position in DISCIPLINES:
        Discipline.objects.get_or_create(
            slug=slug,
            defaults={'name': name, 'color': color, 'position': position},
        )


def unseed(apps, schema_editor):
    Discipline = apps.get_model('core', 'Discipline')
    Discipline.objects.filter(slug__in=[slug for _, slug, _, _ in DISCIPLINES]).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0001_initial')]

    operations = [migrations.RunPython(seed, unseed)]
