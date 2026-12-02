"""Starting identifier kinds (R4a). HN is per site (decision A2). Editable later."""
from django.db import migrations


def seed(apps, schema_editor):
    apps.get_model("core", "ChoiceOption").objects.get_or_create(
        group="client_identifier", code="hn", defaults={"label": "HN", "sort_order": 0}
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0017_alter_choiceoption_group")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
