from django.db import migrations

# From design.md M1. Labels can be changed later in configuration.
SOURCES = [
    ("walk_in", "Walk-in"),
    ("online", "ออนไลน์"),
    ("field_reach", "Reach ภาคสนาม"),
    ("coupon", "คูปอง / SNS"),
    ("referral_in", "ส่งต่อจากหน่วยงานอื่น"),
]


def seed_sources(apps, schema_editor):
    option = apps.get_model("core", "ChoiceOption")
    for order, (code, label) in enumerate(SOURCES):
        option.objects.get_or_create(
            group="visit_source", code=code, defaults={"label": label, "sort_order": order}
        )


class Migration(migrations.Migration):
    dependencies = [
        ("visits", "0001_initial"),
        ("core", "0007_alter_choiceoption_group"),
    ]

    operations = [migrations.RunPython(seed_sources, migrations.RunPython.noop)]
