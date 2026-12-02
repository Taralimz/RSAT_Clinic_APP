"""Reporting views without PII (D11, D36, D86).

Everything a report counts comes from these views, for both the Django report
pages and Metabase, so each number has one definition. Rules for every view:
- No name, ID number, phone, LINE, address, UIC, nickname or HN. People appear
  only as person_ref: the report_ref of the client after merging duplicates.
- Soft-deleted rows are left out.
- Dates are local dates in Asia/Bangkok.
- site_id stays so callers can limit rows to the sites a user may report on.
"""
from django.db import migrations

VIEWS = """
CREATE SCHEMA IF NOT EXISTS reporting;

CREATE VIEW reporting.person AS
SELECT c.id AS client_id,
       COALESCE(m.report_ref, c.report_ref) AS person_ref,
       c.site_id AS home_site_id,
       c.birth_year, c.sex_at_birth, c.gender_identity, c.nationality
FROM client c
LEFT JOIN client m ON m.id = c.merged_into_id
WHERE c.deleted_at IS NULL;

CREATE VIEW reporting.encounter AS
SELECT v.id AS encounter_id, v.site_id, s.code AS site_code, p.person_ref,
       ss.service_date, v.status, v.source, v.kp,
       CASE WHEN p.birth_year IS NULL THEN NULL
            ELSE EXTRACT(YEAR FROM ss.service_date)::int - p.birth_year END AS age,
       p.sex_at_birth, p.gender_identity
FROM visit v
JOIN site s ON s.id = v.site_id
JOIN service_session ss ON ss.id = v.session_id
JOIN reporting.person p ON p.client_id = v.client_id
WHERE v.deleted_at IS NULL;

CREATE VIEW reporting.service_record AS
SELECT r.id AS service_record_id, r.encounter_id, r.site_id, p.person_ref,
       m.code AS module, r.status, r.step, r.episode_id,
       (r.created_at AT TIME ZONE 'Asia/Bangkok')::date AS started_on,
       (r.completed_at AT TIME ZONE 'Asia/Bangkok')::date AS completed_on
FROM service_record r
JOIN service_module m ON m.id = r.module_id
JOIN reporting.person p ON p.client_id = r.client_id
WHERE r.deleted_at IS NULL;

CREATE VIEW reporting.episode AS
SELECT e.id AS episode_id, e.site_id, p.person_ref, m.code AS module,
       e.status, e.started_on, e.ended_on
FROM service_episode e
JOIN service_module m ON m.id = e.module_id
JOIN reporting.person p ON p.client_id = e.client_id
WHERE e.deleted_at IS NULL;

CREATE VIEW reporting.test_result AS
SELECT d.id AS diagnosis_id, d.visit_id AS encounter_id, d.site_id, en.site_code,
       en.person_ref, t.code AS test_code, t.report_group, d.result,
       COALESCE(rc.category, 'unclassified') AS category, d.is_correction,
       (d.created_at AT TIME ZONE 'Asia/Bangkok')::date AS confirmed_on,
       (d.notified_at AT TIME ZONE 'Asia/Bangkok')::date AS notified_on,
       en.kp, en.age, en.sex_at_birth, en.gender_identity, en.source
FROM diagnosis d
JOIN test_type t ON t.id = d.test_type_id
JOIN reporting.encounter en ON en.encounter_id = d.visit_id
LEFT JOIN report_result_class rc
       ON rc.test_type_id = d.test_type_id AND rc.result = d.result
      AND rc.deleted_at IS NULL
WHERE d.deleted_at IS NULL AND d.status = 'current';

CREATE VIEW reporting.pending_order AS
SELECT o.id AS order_id, o.visit_id AS encounter_id, o.site_id, t.code AS test_code,
       t.report_group, o.status,
       (o.created_at AT TIME ZONE 'Asia/Bangkok')::date AS ordered_on
FROM lab_order o
JOIN test_type t ON t.id = o.test_type_id
WHERE o.deleted_at IS NULL AND o.status <> 'confirmed';

CREATE VIEW reporting.referral AS
SELECT r.id AS referral_id, r.site_id, p.person_ref,
       CASE WHEN r.target_module_id IS NULL THEN 'external' ELSE 'internal' END AS kind,
       m.code AS target_module, r.status, r.diagnosis_id,
       t.report_group, COALESCE(rc.category, 'unclassified') AS category,
       COALESCE((d.notified_at AT TIME ZONE 'Asia/Bangkok')::date,
                CASE WHEN r.diagnosis_id IS NULL
                     THEN (r.created_at AT TIME ZONE 'Asia/Bangkok')::date END) AS known_on,
       r.treatment_started_on
FROM referral r
JOIN reporting.person p ON p.client_id = r.client_id
LEFT JOIN service_module m ON m.id = r.target_module_id
LEFT JOIN diagnosis d ON d.id = r.diagnosis_id
LEFT JOIN test_type t ON t.id = d.test_type_id
LEFT JOIN report_result_class rc
       ON rc.test_type_id = d.test_type_id AND rc.result = d.result
      AND rc.deleted_at IS NULL
WHERE r.deleted_at IS NULL;

CREATE VIEW reporting.appointment AS
SELECT a.id AS appointment_id, a.site_id, p.person_ref, m.code AS module,
       at.code AS appointment_type, a.due_date, a.status, a.closed_on,
       a.created_automatically, a.rescheduled_to_id IS NOT NULL AS rebooked
FROM appointment a
JOIN appointment_type at ON at.id = a.appointment_type_id
JOIN reporting.person p ON p.client_id = a.client_id
LEFT JOIN service_module m ON m.id = a.module_id
WHERE a.deleted_at IS NULL;
"""

DROP = """
DROP SCHEMA IF EXISTS reporting CASCADE;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("reports", "0002_seed_report_groups"),
        ("clients", "0006_client_report_ref_required"),
        ("lab", "0006_testtype_report_group"),
        ("followup", "0010_seed_channels_and_backfill_appointment_module"),
        ("visits", "0010_move_testing_steps_to_service_records"),
    ]

    operations = [migrations.RunSQL(VIEWS, DROP)]
