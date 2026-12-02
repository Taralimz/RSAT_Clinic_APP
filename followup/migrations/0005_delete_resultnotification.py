"""result_notification moves to the testing module (R2b).

Only Django's model state moves. The table, its data and its append-only trigger
stay as they are; modules/testing/migrations/0001_initial.py takes the state over.
"""
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("followup", "0004_seed_setting_and_lock_events"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[migrations.DeleteModel(name="ResultNotification")],
            database_operations=[],
        ),
    ]
