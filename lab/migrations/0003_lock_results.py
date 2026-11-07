from django.db import migrations

CREATE = """
CREATE FUNCTION result_value_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'reported result values cannot be changed or removed';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER result_value_locked
BEFORE UPDATE OR DELETE ON result_value
FOR EACH ROW EXECUTE FUNCTION result_value_reject_change();

CREATE FUNCTION result_set_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'result sets are never removed';
    END IF;
    IF NEW.order_id IS DISTINCT FROM OLD.order_id
        OR NEW.site_id IS DISTINCT FROM OLD.site_id
        OR NEW.version IS DISTINCT FROM OLD.version
        OR NEW.reported_by_id IS DISTINCT FROM OLD.reported_by_id
        OR NEW.reported_at IS DISTINCT FROM OLD.reported_at
        OR NEW.correction_reason IS DISTINCT FROM OLD.correction_reason
        OR NEW.deleted_at IS DISTINCT FROM OLD.deleted_at THEN
        RAISE EXCEPTION 'reported result details cannot be changed';
    END IF;
    IF OLD.reviewed_by_id IS NOT NULL AND (
        NEW.reviewed_by_id IS DISTINCT FROM OLD.reviewed_by_id
        OR NEW.reviewed_at IS DISTINCT FROM OLD.reviewed_at
        OR NEW.review_note IS DISTINCT FROM OLD.review_note) THEN
        RAISE EXCEPTION 'a review cannot be changed';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status AND NOT (
        (OLD.status = 'reported' AND NEW.status IN ('confirmed', 'rejected'))
        OR (OLD.status = 'confirmed' AND NEW.status = 'superseded')) THEN
        RAISE EXCEPTION 'invalid result status change';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER result_set_guarded
BEFORE UPDATE OR DELETE ON result_set
FOR EACH ROW EXECUTE FUNCTION result_set_guard();

CREATE FUNCTION diagnosis_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'diagnoses are never removed';
    END IF;
    IF NEW.visit_id IS DISTINCT FROM OLD.visit_id
        OR NEW.order_id IS DISTINCT FROM OLD.order_id
        OR NEW.site_id IS DISTINCT FROM OLD.site_id
        OR NEW.result_set_id IS DISTINCT FROM OLD.result_set_id
        OR NEW.test_type_id IS DISTINCT FROM OLD.test_type_id
        OR NEW.result IS DISTINCT FROM OLD.result
        OR NEW.rule_version_id IS DISTINCT FROM OLD.rule_version_id
        OR NEW.is_correction IS DISTINCT FROM OLD.is_correction
        OR NEW.deleted_at IS DISTINCT FROM OLD.deleted_at THEN
        RAISE EXCEPTION 'diagnoses come from the rules engine and cannot be edited';
    END IF;
    IF NEW.status IS DISTINCT FROM OLD.status
        AND NOT (OLD.status = 'current' AND NEW.status = 'superseded') THEN
        RAISE EXCEPTION 'invalid diagnosis status change';
    END IF;
    IF OLD.notified_at IS NOT NULL AND NEW.notified_at IS DISTINCT FROM OLD.notified_at THEN
        RAISE EXCEPTION 'notification time cannot be changed';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER diagnosis_guarded
BEFORE UPDATE OR DELETE ON diagnosis
FOR EACH ROW EXECUTE FUNCTION diagnosis_guard();
"""

DROP = """
DROP TRIGGER diagnosis_guarded ON diagnosis;
DROP FUNCTION diagnosis_guard();
DROP TRIGGER result_set_guarded ON result_set;
DROP FUNCTION result_set_guard();
DROP TRIGGER result_value_locked ON result_value;
DROP FUNCTION result_value_reject_change();
"""


class Migration(migrations.Migration):
    dependencies = [("lab", "0002_testtype_interpretation_rule_code_and_more")]

    operations = [migrations.RunSQL(CREATE, DROP)]
