"""Copy the insurance right from referrals to the client (R4a, D81).

Expand → backfill → contract: clients 0003 added the column, this fills it from
each client's latest referral that has a right, and followup 0006 drops the old one.
"""
from django.db import migrations


def forward(apps, schema_editor):
    client_model = apps.get_model("clients", "Client")
    referral_model = apps.get_model("followup", "Referral")
    latest = {}
    for referral in referral_model.objects.exclude(insurance_right="").order_by("pk"):
        latest[referral.client_id] = referral.insurance_right
    for client_id, right in latest.items():
        client_model.objects.filter(pk=client_id, insurance_right="").update(insurance_right=right)


def backward(apps, schema_editor):
    client_model = apps.get_model("clients", "Client")
    referral_model = apps.get_model("followup", "Referral")
    for client in client_model.objects.exclude(insurance_right=""):
        referral_model.objects.filter(client_id=client.pk, insurance_right="").update(
            insurance_right=client.insurance_right
        )


class Migration(migrations.Migration):
    dependencies = [
        ("clients", "0003_client_insurance_right_clientidentifier"),
        ("followup", "0005_delete_resultnotification"),
    ]

    operations = [migrations.RunPython(forward, backward)]
