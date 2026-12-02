"""Give every existing visit with Pre-test or lab orders a testing service record.

Expand → backfill → contract (docs/architecture.md section 11): 0006 and lab 0004
added nullable columns, this fills them, and the next migrations make them required.
"""
from django.db import migrations
from django.db.models import Max

CODE = "testing"


def backfill(apps, schema_editor):
    module = apps.get_model("core", "ServiceModule").objects.get(code=CODE)
    visit_model = apps.get_model("visits", "Visit")
    record_model = apps.get_model("visits", "ServiceRecord")
    assessment_model = apps.get_model("visits", "RiskAssessment")
    order_model = apps.get_model("lab", "LabOrder")
    event_model = apps.get_model("visits", "VisitEvent")

    with_orders = order_model.objects.values("visit_id")
    with_pretest = assessment_model.objects.values("visit_id")
    visits = visit_model.objects.filter(pk__in=with_orders) | visit_model.objects.filter(
        pk__in=with_pretest
    )
    for visit in visits.distinct().order_by("pk"):
        record = record_model.objects.filter(encounter=visit, module=module).first()
        if record is None:
            status, completed_at, reason = "in_progress", None, ""
            if visit.status == "done":
                status = "completed"
                completed_at = event_model.objects.filter(visit=visit, status="done").aggregate(
                    at=Max("at")
                )["at"]
            elif visit.status == "left":
                status, reason = "cancelled", "ออกก่อนรับบริการ"
            record = record_model.objects.create(
                site_id=visit.site_id,
                encounter=visit,
                client_id=visit.client_id,
                module=module,
                status=status,
                completed_at=completed_at,
                cancel_reason=reason,
                created_by_id=visit.created_by_id,
                updated_by_id=visit.created_by_id,
            )
        for row in order_model.objects.filter(visit=visit, service_record__isnull=True):
            row.service_record = record
            row.save(update_fields=["service_record"])
        for row in assessment_model.objects.filter(visit=visit, service_record__isnull=True):
            row.service_record = record
            row.save(update_fields=["service_record"])


class Migration(migrations.Migration):
    dependencies = [
        ("visits", "0006_riskassessment_service_record"),
        ("lab", "0004_laborder_service_record"),
        ("core", "0016_seed_testing_module"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
