from django.db import migrations

OPTIONS = {
    "sex_at_birth": [
        ("male", "ชาย"),
        ("female", "หญิง"),
        ("intersex", "Intersex"),
        ("not_stated", "ไม่ประสงค์ระบุ"),
    ],
    "gender_identity": [
        ("man", "ชาย"),
        ("woman", "หญิง"),
        ("trans_man", "ชายข้ามเพศ"),
        ("trans_woman", "หญิงข้ามเพศ"),
        ("non_binary", "Non-binary"),
        ("not_stated", "ไม่ประสงค์ระบุ"),
    ],
    "nationality": [
        ("thai", "ไทย"),
        ("other", "อื่น ๆ"),
    ],
}


def seed_options(apps, schema_editor):
    option = apps.get_model("core", "ChoiceOption")
    for group, choices in OPTIONS.items():
        for order, (code, label) in enumerate(choices):
            option.objects.get_or_create(
                group=group, code=code, defaults={"label": label, "sort_order": order}
            )


class Migration(migrations.Migration):
    dependencies = [("core", "0005_staff_options")]

    operations = [migrations.RunPython(seed_options, migrations.RunPython.noop)]
