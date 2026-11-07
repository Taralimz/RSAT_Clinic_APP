from django.db import migrations

ROLES = [
    ("REC", "เจ้าหน้าที่ต้อนรับ / Reach"),
    ("CNS", "Counselor"),
    ("LAB", "เจ้าหน้าที่ Lab"),
    ("MT", "นักเทคนิคการแพทย์"),
    ("LNK", "เจ้าหน้าที่ติดตาม / Linkage"),
    ("MD", "แพทย์ / พยาบาล"),
    ("SA", "Site admin"),
    ("ME", "ผู้จัดการโครงการ / M&E"),
    ("RES", "ผู้วิจัย"),
    ("FA", "ผู้ดูแลฟอร์ม"),
    ("SU", "Super admin"),
]


def seed_roles(apps, schema_editor):
    role = apps.get_model("core", "Role")
    for code, name in ROLES:
        role.objects.get_or_create(code=code, defaults={"name": name})


class Migration(migrations.Migration):
    dependencies = [("core", "0002_audit_log_append_only")]

    operations = [migrations.RunPython(seed_roles, migrations.RunPython.noop)]
