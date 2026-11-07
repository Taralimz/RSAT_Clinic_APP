from django.db import migrations

CREATE_TRIGGERS = """
CREATE FUNCTION rule_version_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'approved rule versions cannot be changed or removed';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER rule_version_locked
BEFORE UPDATE ON rule_version
FOR EACH ROW
WHEN (
    OLD.status <> 'draft' AND (
        NEW.logic IS DISTINCT FROM OLD.logic
        OR NEW.allowed_results IS DISTINCT FROM OLD.allowed_results
        OR NEW.test_cases IS DISTINCT FROM OLD.test_cases
        OR NEW.rule_id IS DISTINCT FROM OLD.rule_id
        OR NEW.version IS DISTINCT FROM OLD.version
        OR NEW.approved_by_id IS DISTINCT FROM OLD.approved_by_id
        OR NEW.approved_at IS DISTINCT FROM OLD.approved_at
    )
)
EXECUTE FUNCTION rule_version_reject_change();

CREATE TRIGGER rule_version_no_delete
BEFORE DELETE ON rule_version
FOR EACH ROW EXECUTE FUNCTION rule_version_reject_change();
"""

DROP_TRIGGERS = """
DROP TRIGGER rule_version_no_delete ON rule_version;
DROP TRIGGER rule_version_locked ON rule_version;
DROP FUNCTION rule_version_reject_change();
"""


class Migration(migrations.Migration):
    dependencies = [("rules", "0001_initial")]

    operations = [migrations.RunSQL(CREATE_TRIGGERS, DROP_TRIGGERS)]
