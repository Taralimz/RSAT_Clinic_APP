"""Reference code for reports (D36, D85): expand, backfill, then contract.

A single AddField with a callable default would give every existing row the same
value, so the column is added empty, filled one row at a time, then made required.
"""
import secrets

from django.db import migrations, models


def backfill(apps, schema_editor):
    client_model = apps.get_model("clients", "Client")
    used = set(client_model.objects.exclude(report_ref=None).values_list("report_ref", flat=True))
    for client in client_model.objects.filter(report_ref=None).order_by("pk"):
        code = "P" + secrets.token_hex(5).upper()
        while code in used:
            code = "P" + secrets.token_hex(5).upper()
        used.add(code)
        client.report_ref = code
        client.save(update_fields=["report_ref"])


class Migration(migrations.Migration):
    dependencies = [("clients", "0004_backfill_insurance_right")]

    operations = [
        migrations.AddField(
            model_name="client",
            name="report_ref",
            field=models.CharField(
                max_length=20, null=True, verbose_name="รหัสอ้างอิงในรายงาน"
            ),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
