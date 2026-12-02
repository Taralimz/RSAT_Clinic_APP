from django.db import migrations

# Starting list for the clinic to confirm. Editable on the options page.
RIGHTS = [
    ("uc", "หลักประกันสุขภาพถ้วนหน้า (บัตรทอง)"),
    ("social_security", "ประกันสังคม"),
    ("civil_servant", "สวัสดิการข้าราชการ"),
    ("self_pay", "ชำระเอง"),
    ("other", "อื่น ๆ"),
    ("unknown", "ไม่ทราบ"),
]


def seed_rights(apps, schema_editor):
    option = apps.get_model("core", "ChoiceOption")
    for order, (code, label) in enumerate(RIGHTS):
        option.objects.get_or_create(
            group="insurance_right", code=code, defaults={"label": label, "sort_order": order}
        )


class Migration(migrations.Migration):
    dependencies = [("core", "0012_alter_choiceoption_group")]

    operations = [migrations.RunPython(seed_rights, migrations.RunPython.noop)]
