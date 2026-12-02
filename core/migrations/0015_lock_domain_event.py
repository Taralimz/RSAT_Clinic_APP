from django.db import migrations

LOCK = """
CREATE FUNCTION domain_event_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'domain events are append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER domain_event_append_only
BEFORE UPDATE OR DELETE ON domain_event
FOR EACH ROW EXECUTE FUNCTION domain_event_reject_change();
"""

UNLOCK = """
DROP TRIGGER domain_event_append_only ON domain_event;
DROP FUNCTION domain_event_reject_change();
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0014_servicemodule_domainevent_siteservicemodule")]

    operations = [migrations.RunSQL(LOCK, UNLOCK)]
