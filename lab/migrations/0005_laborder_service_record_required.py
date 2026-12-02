import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("lab", "0004_laborder_service_record"),
        ("visits", "0007_backfill_testing_records"),
    ]

    operations = [
        migrations.AlterField(
            model_name="laborder",
            name="service_record",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="lab_orders",
                to="visits.servicerecord",
            ),
        ),
    ]
