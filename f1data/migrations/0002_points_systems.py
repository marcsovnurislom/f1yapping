from django.db import migrations

# Points as data, not code. Fastest-lap point: none from 2025 (it existed 2019–2024).
SYSTEMS = [
    {
        "name": "2025+: 25-18-15… / спринт 8-7-6…",
        "valid_from": 2025,
        "race": [25, 18, 15, 12, 10, 8, 6, 4, 2, 1],
        "sprint": [8, 7, 6, 5, 4, 3, 2, 1],
    },
]


def add(apps, schema_editor):
    PointsSystem = apps.get_model("f1data", "PointsSystem")
    for system in SYSTEMS:
        PointsSystem.objects.update_or_create(valid_from=system["valid_from"], defaults=system)


def remove(apps, schema_editor):
    apps.get_model("f1data", "PointsSystem").objects.filter(valid_from__in=[s["valid_from"] for s in SYSTEMS]).delete()


class Migration(migrations.Migration):
    dependencies = [("f1data", "0001_initial")]
    operations = [migrations.RunPython(add, remove)]
