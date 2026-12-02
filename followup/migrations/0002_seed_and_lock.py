from django.db import migrations

# From design.md M7. Days for "inconclusive" and "treatment follow-up" are not in the
# design and are placeholders to be set later on the appointment types page.
TYPES = [
    ("retest_45d", "ตรวจซ้ำ 45 วัน", 45),
    ("retest_3m", "ตรวจซ้ำ 3 เดือน", 90),
    ("retest_6m", "ตรวจซ้ำ 6 เดือน", 180),
    ("window_retest", "ตรวจซ้ำหลัง Window period", 14),
    ("inconclusive_retest", "ตรวจซ้ำกรณีผลไม่ชัด", 14),
    ("treatment_followup", "ติดตามการรักษา", 90),
]

LOCK = """
CREATE FUNCTION result_notification_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'result notification history is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER result_notification_append_only
BEFORE UPDATE OR DELETE ON result_notification
FOR EACH ROW EXECUTE FUNCTION result_notification_reject_change();
"""

UNLOCK = """
DROP TRIGGER result_notification_append_only ON result_notification;
DROP FUNCTION result_notification_reject_change();
"""


def seed_types(apps, schema_editor):
    appointment_type = apps.get_model("followup", "AppointmentType")
    for code, name, days in TYPES:
        appointment_type.objects.get_or_create(
            code=code, defaults={"name": name, "default_days": days}
        )


class Migration(migrations.Migration):
    dependencies = [("followup", "0001_initial")]

    operations = [
        migrations.RunPython(seed_types, migrations.RunPython.noop),
        migrations.RunSQL(LOCK, UNLOCK),
    ]
