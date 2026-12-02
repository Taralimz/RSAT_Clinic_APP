"""Contract step: the insurance right now lives on the client (clients 0004)."""

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('followup', '0005_delete_resultnotification'),
        ('clients', '0004_backfill_insurance_right'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='referral',
            name='insurance_right',
        ),
    ]
