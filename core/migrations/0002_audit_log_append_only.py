from django.db import migrations

CREATE_TRIGGER = """
CREATE FUNCTION audit_log_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_log_append_only
BEFORE UPDATE OR DELETE ON audit_log
FOR EACH ROW EXECUTE FUNCTION audit_log_reject_change();
"""

DROP_TRIGGER = """
DROP TRIGGER audit_log_append_only ON audit_log;
DROP FUNCTION audit_log_reject_change();
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]

    operations = [migrations.RunSQL(CREATE_TRIGGER, DROP_TRIGGER)]
