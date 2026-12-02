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


R2B_BEFORE = [("visits", "0009_servicerecord_step_alter_visit_status_and_more")]
R2B_AFTER = [("visits", "0010_move_testing_steps_to_service_records")]


@pytest.mark.django_db
def test_r2b_moves_testing_steps_to_service_records_and_back():
    try:
        apps = migrate(R2B_BEFORE)
        site = apps.get_model("core", "Site").objects.create(code="MB", name="สมมติ", status="active")
        client_model = apps.get_model("clients", "Client")
        session = apps.get_model("visits", "ServiceSession").objects.create(site=site, kind="fixed")
        module = apps.get_model("core", "ServiceModule").objects.get(code="testing")
        visit_model = apps.get_model("visits", "Visit")
        event_model = apps.get_model("visits", "VisitEvent")
        record_model = apps.get_model("visits", "ServiceRecord")

        def visit(status, history):
            # One client per visit: a client may have only one unfinished visit.
            client = client_model.objects.create(site=site, uic=f"FICTION{status[:6].upper()}")
            row = visit_model.objects.create(
                site=site, client=client, session=session, status=status, source="walk_in"
            )
            for step in history:
                event_model.objects.create(site=site, visit=row, status=step)
            return row

        waiting = visit("registration", ["registration"])
        # Moved to Pre-test but not saved yet: R2a had no record for it.
        no_record = visit("pretest", ["registration", "pretest"])
        at_specimen = visit("specimen", ["registration", "pretest", "specimen"])
        record_model.objects.create(
            site=site, encounter=at_specimen, client_id=at_specimen.client_id, module=module
        )
        done = visit("done", ["registration", "pretest", "specimen", "waiting_result",
                              "posttest", "done"])
        record_model.objects.create(
            site=site, encounter=done, client_id=done.client_id, module=module, status="completed"
        )

        apps = migrate(R2B_AFTER)
        visits = apps.get_model("visits", "Visit").objects
        records = apps.get_model("visits", "ServiceRecord").objects
        steps = apps.get_model("visits", "ServiceStepEvent").objects
        events = apps.get_model("visits", "VisitEvent").objects
        assert visits.get(pk=waiting.pk).status == "waiting"
        assert visits.get(pk=no_record.pk).status == "in_service"
        assert records.get(encounter_id=no_record.pk).step == "pretest"
        assert records.get(encounter_id=at_specimen.pk).step == "specimen"
        assert visits.get(pk=done.pk).status == "done"
        assert records.get(encounter_id=done.pk).step == "posttest"
        assert list(
            steps.filter(service_record__encounter_id=done.pk).values_list("step", flat=True)
        ) == ["pretest", "specimen", "waiting_result", "posttest"]
        live = events.filter(visit_id=done.pk, deleted_at__isnull=True)
        assert list(live.values_list("status", flat=True)) == ["waiting", "in_service", "done"]
        # Old step rows are soft-deleted, never removed.
        assert events.filter(visit_id=done.pk).count() == 6

        apps = migrate(R2B_BEFORE)
        visits = apps.get_model("visits", "Visit").objects
        events = apps.get_model("visits", "VisitEvent").objects
        assert visits.get(pk=waiting.pk).status == "registration"
        assert visits.get(pk=at_specimen.pk).status == "specimen"
        assert list(
            events.filter(visit_id=done.pk, deleted_at__isnull=True).values_list("status", flat=True)
        ) == ["registration", "pretest", "specimen", "waiting_result", "posttest", "done"]
    finally:
        migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())


@pytest.mark.django_db
def test_r4a_copies_latest_referral_insurance_right_to_client():
    try:
        apps = migrate([
            ("clients", "0003_client_insurance_right_clientidentifier"),
            ("followup", "0005_delete_resultnotification"),
            ("visits", "0010_move_testing_steps_to_service_records"),
        ])
        site = apps.get_model("core", "Site").objects.create(code="MB", name="สมมติ", status="active")
        client_model = apps.get_model("clients", "Client")
        with_right = client_model.objects.create(site=site, uic="FICTIONR4A1")
        without = client_model.objects.create(site=site, uic="FICTIONR4A2")
        session = apps.get_model("visits", "ServiceSession").objects.create(site=site, kind="fixed")
        visit = apps.get_model("visits", "Visit").objects.create(
            site=site, client=with_right, session=session, status="done", source="walk_in"
        )
        referral = apps.get_model("followup", "Referral")
        for right in ("social_security", "uc"):
            referral.objects.create(
                site=site, client=with_right, visit=visit, reason="สมมติ", insurance_right=right
            )

        apps = migrate([
            ("followup", "0006_remove_referral_insurance_right"),
            ("visits", "0010_move_testing_steps_to_service_records"),
        ])
        clients = apps.get_model("clients", "Client").objects
        assert clients.get(pk=with_right.pk).insurance_right == "uc"
        assert clients.get(pk=without.pk).insurance_right == ""
    finally:
        migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())


@pytest.mark.django_db
def test_r4b_links_old_referrals_to_their_visit_service_record():
    try:
        targets = [
            ("followup", "0007_referral_source_service_record_and_more"),
            ("visits", "0010_move_testing_steps_to_service_records"),
        ]
        apps = migrate(targets)
        site = apps.get_model("core", "Site").objects.create(code="MB", name="สมมติ", status="active")
        client = apps.get_model("clients", "Client").objects.create(site=site, uic="FICTIONR4B")
        session = apps.get_model("visits", "ServiceSession").objects.create(site=site, kind="fixed")
        visit = apps.get_model("visits", "Visit").objects.create(
            site=site, client=client, session=session, status="done", source="walk_in"
        )
        module = apps.get_model("core", "ServiceModule").objects.get(code="testing")
        record = apps.get_model("visits", "ServiceRecord").objects.create(
            site=site, encounter=visit, client=client, module=module, status="completed"
        )
        referral_model = apps.get_model("followup", "Referral")
        with_visit = referral_model.objects.create(site=site, client=client, visit=visit, reason="สมมติ")
        without = referral_model.objects.create(site=site, client=client, reason="สมมติ")

        apps = migrate([("followup", "0008_backfill_referral_source"), targets[1]])
        referrals = apps.get_model("followup", "Referral").objects
        assert referrals.get(pk=with_visit.pk).source_service_record_id == record.pk
        assert referrals.get(pk=without.pk).source_service_record_id is None
    finally:
        migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())


@pytest.mark.django_db
def test_r4c_gives_old_appointments_their_visit_service():
    try:
        targets = [
            ("followup", "0009_appointmentcontact_appointment_close_reason_and_more"),
            ("visits", "0010_move_testing_steps_to_service_records"),
        ]
        apps = migrate(targets)
        site = apps.get_model("core", "Site").objects.create(code="MB", name="สมมติ", status="active")
        client = apps.get_model("clients", "Client").objects.create(site=site, uic="FICTIONR4C")
        session = apps.get_model("visits", "ServiceSession").objects.create(site=site, kind="fixed")
        visit = apps.get_model("visits", "Visit").objects.create(
            site=site, client=client, session=session, status="done", source="walk_in"
        )
        module = apps.get_model("core", "ServiceModule").objects.get(code="testing")
        apps.get_model("visits", "ServiceRecord").objects.create(
            site=site, encounter=visit, client=client, module=module, status="completed"
        )
        kind = apps.get_model("followup", "AppointmentType").objects.get(code="retest_3m")
        appointment_model = apps.get_model("followup", "Appointment")
        from_visit = appointment_model.objects.create(
            site=site, client=client, visit=visit, appointment_type=kind, due_date="2026-01-01"
        )
        manual = appointment_model.objects.create(
            site=site, client=client, appointment_type=kind, due_date="2026-01-01"
        )

        apps = migrate([("followup", "0010_seed_channels_and_backfill_appointment_module"), targets[1]])
        rows = apps.get_model("followup", "Appointment").objects
        assert rows.get(pk=from_visit.pk).module_id == module.pk
        assert rows.get(pk=manual.pk).module_id is None
        assert apps.get_model("core", "ChoiceOption").objects.filter(
            group="contact_channel", code="phone"
        ).exists()
    finally:
        migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
