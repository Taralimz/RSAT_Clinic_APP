import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("visits", "0007_backfill_testing_records")]

    operations = [
        migrations.AlterField(
            model_name="riskassessment",
            name="service_record",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="risk_assessments",
                to="visits.servicerecord",
            ),
        ),
    ]
