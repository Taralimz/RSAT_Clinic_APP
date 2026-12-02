"""The R2a backfill gives old visits a testing service record. Fictional data only."""
import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [
    ("visits", "0006_riskassessment_service_record"),
    ("lab", "0004_laborder_service_record"),
    ("core", "0016_seed_testing_module"),
]
AFTER = [
    ("visits", "0008_riskassessment_service_record_required"),
    ("lab", "0005_laborder_service_record_required"),
]


def migrate(targets):
    # A real migrate commits between migrations. In one test transaction, deferred
    # foreign key checks must be run first or ALTER TABLE refuses to run.
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(targets)
    return executor.loader.project_state(targets).apps


@pytest.mark.django_db
def test_backfill_links_old_visits_to_testing_records():
    try:
        apps = migrate(BEFORE)
        site = apps.get_model("core", "Site").objects.create(code="MB", name="สมมติ", status="active")
        client = apps.get_model("clients", "Client").objects.create(site=site, uic="FICTION001")
        session = apps.get_model("visits", "ServiceSession").objects.create(site=site, kind="fixed")
        test = apps.get_model("lab", "TestType").objects.create(code="fictional_mig", name="สมมติ")
        visit_model = apps.get_model("visits", "Visit")
        order_model = apps.get_model("lab", "LabOrder")
        done = visit_model.objects.create(
            site=site, client=client, session=session, status="done", source="walk_in"
        )
        apps.get_model("visits", "VisitEvent").objects.create(site=site, visit=done, status="done")
        order_model.objects.create(site=site, visit=done, test_type=test)
        apps.get_model("visits", "RiskAssessment").objects.create(site=site, visit=done)
        left = visit_model.objects.create(
            site=site, client=client, session=session, status="left", source="walk_in"
        )
        order_model.objects.create(site=site, visit=left, test_type=test)
        empty = visit_model.objects.create(
            site=site, client=client, session=session, status="left", source="walk_in"
        )

        apps = migrate(AFTER)
        records = apps.get_model("visits", "ServiceRecord").objects
        assert records.get(encounter_id=done.pk).status == "completed"
        assert records.get(encounter_id=done.pk).completed_at is not None
        assert records.get(encounter_id=left.pk).status == "cancelled"
        assert not records.filter(encounter_id=empty.pk).exists()
        assert not apps.get_model("lab", "LabOrder").objects.filter(
            service_record__isnull=True
        ).exists()
    finally:
        migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
