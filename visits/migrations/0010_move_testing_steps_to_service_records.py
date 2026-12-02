"""Move the testing steps off the visit and onto its testing service record (R2b).

Before: visit.status was registration → pretest → specimen → waiting_result →
posttest → done/left. After: visit.status is waiting → in_service → done/left and
the testing record keeps step pretest → specimen → waiting_result → posttest.

Visit events for the steps are copied to service_step_event. The old step rows in
visit_event are soft-deleted, never removed, so the reverse can restore them.
"""
from django.db import migrations
from django.utils import timezone

CODE = "testing"
STEPS = ("pretest", "specimen", "waiting_result", "posttest")


def _testing_record(record_model, visit, module):
    return (
        record_model.objects.filter(encounter=visit, module=module)
        .exclude(status="cancelled")
        .first()
        or record_model.objects.filter(encounter=visit, module=module).order_by("-pk").first()
    )


def forward(apps, schema_editor):
    module = apps.get_model("core", "ServiceModule").objects.get(code=CODE)
    visit_model = apps.get_model("visits", "Visit")
    event_model = apps.get_model("visits", "VisitEvent")
    record_model = apps.get_model("visits", "ServiceRecord")
    step_model = apps.get_model("visits", "ServiceStepEvent")
    now = timezone.now()

    for visit in visit_model.objects.order_by("pk"):
        events = list(event_model.objects.filter(visit=visit).order_by("at", "pk"))
        step_events = [event for event in events if event.status in STEPS]
        record = _testing_record(record_model, visit, module)
        if visit.status in STEPS and (record is None or record.status != "in_progress"):
            # Visits moved to Pre-test before saving it had no record yet (R2a).
            record = record_model.objects.create(
                site_id=visit.site_id,
                encounter=visit,
                client_id=visit.client_id,
                module=module,
                created_by_id=visit.created_by_id,
                updated_by_id=visit.created_by_id,
            )
        if record is not None:
            if visit.status in STEPS:
                record.step = visit.status
            elif step_events:
                record.step = step_events[-1].status
            record.save(update_fields=["step"])
            for event in step_events:
                step_model.objects.create(
                    site_id=event.site_id,
                    service_record=record,
                    step=event.status,
                    at=event.at,
                    created_by_id=event.created_by_id,
                    updated_by_id=event.created_by_id,
                )

        if visit.status == "registration":
            visit.status = "waiting"
        elif visit.status in STEPS:
            visit.status = "in_service"
        visit.save(update_fields=["status"])

        for event in events:
            if event.status == "registration":
                event.status = "waiting"
            elif event.status == "pretest":
                event.status = "in_service"
            elif event.status in STEPS:
                event.deleted_at = now
            else:
                continue
            event.save(update_fields=["status", "deleted_at"])


def backward(apps, schema_editor):
    module = apps.get_model("core", "ServiceModule").objects.get(code=CODE)
    visit_model = apps.get_model("visits", "Visit")
    event_model = apps.get_model("visits", "VisitEvent")
    record_model = apps.get_model("visits", "ServiceRecord")

    for visit in visit_model.objects.order_by("pk"):
        if visit.status == "waiting":
            visit.status = "registration"
        elif visit.status == "in_service":
            record = _testing_record(record_model, visit, module)
            visit.status = record.step if record and record.step in STEPS else "pretest"
        visit.save(update_fields=["status"])
    event_model.objects.filter(status="waiting").update(status="registration")
    event_model.objects.filter(status="in_service").update(status="pretest")
    event_model.objects.filter(status__in=STEPS[1:], deleted_at__isnull=False).update(
        deleted_at=None
    )


class Migration(migrations.Migration):
    dependencies = [
        ("visits", "0009_servicerecord_step_alter_visit_status_and_more"),
        ("core", "0016_seed_testing_module"),
    ]

    operations = [migrations.RunPython(forward, backward)]
