"""Starting report groups for tests (D84). The clinic assigns each test to a group."""
from django.db import migrations

GROUPS = [
    ("hiv", "HIV"),
    ("syphilis", "ซิฟิลิส"),
    ("hcv", "HCV"),
    ("ngct", "NG/CT"),
]


def seed(apps, schema_editor):
    option = apps.get_model("core", "ChoiceOption")
    for order, (code, label) in enumerate(GROUPS):
        option.objects.get_or_create(
            group="report_test_group", code=code, defaults={"label": label, "sort_order": order}
        )


class Migration(migrations.Migration):
    dependencies = [
        ("reports", "0001_initial"),
        ("core", "0020_alter_choiceoption_group"),
    ]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
