"""Contract step for report_ref: every client now has one, so it becomes required."""
from django.db import migrations, models
from django.db.models import Value
from django.db.models.functions import MD5, Cast, Concat, Random, Substr, Upper

import clients.models


class Migration(migrations.Migration):
    dependencies = [("clients", "0005_client_report_ref")]

    operations = [
        migrations.AlterField(
            model_name="client",
            name="report_ref",
            field=models.CharField(
                default=clients.models.new_report_ref,
                db_default=Concat(
                    Value("P"),
                    Upper(Substr(MD5(Cast(Random(), output_field=models.TextField())), 1, 10)),
                ),
                max_length=20,
                unique=True,
                verbose_name="รหัสอ้างอิงในรายงาน",
            ),
        ),
    ]
