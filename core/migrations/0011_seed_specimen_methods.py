from django.db import migrations

# Starting list for the lab team to confirm. Editable on the options page.
METHODS = [
    ("venous_blood", "เจาะเลือดจากหลอดเลือดดำ"),
    ("fingerprick", "เจาะปลายนิ้ว"),
    ("urine", "ปัสสาวะ"),
    ("rectal_swab", "Swab ทวารหนัก"),
    ("throat_swab", "Swab คอ"),
]


def seed_methods(apps, schema_editor):
    option = apps.get_model("core", "ChoiceOption")
    for order, (code, label) in enumerate(METHODS):
        option.objects.get_or_create(
            group="specimen_method", code=code, defaults={"label": label, "sort_order": order}
        )


class Migration(migrations.Migration):
    dependencies = [("core", "0010_alter_choiceoption_group")]

    operations = [migrations.RunPython(seed_methods, migrations.RunPython.noop)]
