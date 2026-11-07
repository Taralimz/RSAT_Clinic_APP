from django.db import migrations

# Starting list for M&E to confirm. Labels and the list can change on the options page.
KP = [
    ("msm", "MSM ชายมีเพศสัมพันธ์กับชาย"),
    ("tgw", "TGW หญิงข้ามเพศ"),
    ("msw", "MSW พนักงานบริการชาย"),
    ("tgsw", "TGSW พนักงานบริการหญิงข้ามเพศ"),
    ("fsw", "FSW พนักงานบริการหญิง"),
    ("pwid", "PWID ผู้ใช้สารเสพติดด้วยวิธีฉีด"),
    ("non_kp", "ไม่อยู่ในกลุ่ม KP"),
]


def seed_kp(apps, schema_editor):
    option = apps.get_model("core", "ChoiceOption")
    for order, (code, label) in enumerate(KP):
        option.objects.get_or_create(
            group="kp", code=code, defaults={"label": label, "sort_order": order}
        )


class Migration(migrations.Migration):
    dependencies = [("core", "0008_alter_choiceoption_group")]

    operations = [migrations.RunPython(seed_kp, migrations.RunPython.noop)]
