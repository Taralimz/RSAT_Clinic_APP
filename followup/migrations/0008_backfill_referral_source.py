"""Link existing referrals to the service record they came from (R4b).

A referral from a result takes the service record of the lab order behind it.
Others take the live testing record of their visit, if there is one.
"""
from django.db import migrations


def forward(apps, schema_editor):
    referral_model = apps.get_model("followup", "Referral")
    record_model = apps.get_model("visits", "ServiceRecord")
    for referral in referral_model.objects.filter(source_service_record__isnull=True):
        record_id = None
        if referral.diagnosis_id is not None:
            record_id = referral.diagnosis.order.service_record_id
        elif referral.visit_id is not None:
            record = (
                record_model.objects.filter(encounter_id=referral.visit_id)
                .exclude(status="cancelled")
                .order_by("pk")
                .first()
            )
            record_id = record.pk if record else None
        if record_id is not None:
            referral.source_service_record_id = record_id
            referral.save(update_fields=["source_service_record"])


class Migration(migrations.Migration):
    dependencies = [
        ("followup", "0007_referral_source_service_record_and_more"),
        ("lab", "0005_laborder_service_record_required"),
    ]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
