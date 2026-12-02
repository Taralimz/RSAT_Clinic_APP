from django.db import migrations

LOCK = """
CREATE FUNCTION referral_event_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'referral event history is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER referral_event_append_only
BEFORE UPDATE OR DELETE ON referral_event
FOR EACH ROW EXECUTE FUNCTION referral_event_reject_change();
"""

UNLOCK = """
DROP TRIGGER referral_event_append_only ON referral_event;
DROP FUNCTION referral_event_reject_change();
"""


def seed_setting(apps, schema_editor):
    setting = apps.get_model("followup", "LinkageSetting")
    # 7 days is the example in design.md M6. Super admin can change it.
    setting.objects.get_or_create(pk=1, defaults={"alert_days": 7})


class Migration(migrations.Migration):
    dependencies = [("followup", "0003_referral_destination_response_and_more")]

    operations = [
        migrations.RunPython(seed_setting, migrations.RunPython.noop),
        migrations.RunSQL(LOCK, UNLOCK),
    ]
