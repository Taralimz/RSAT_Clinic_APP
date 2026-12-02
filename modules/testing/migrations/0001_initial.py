"""Take over result_notification from followup (R2b). State only: the table exists."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('core', '0016_seed_testing_module'),
        ('followup', '0005_delete_resultnotification'),
        ('lab', '0005_laborder_service_record_required'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(database_operations=[], state_operations=[migrations.CreateModel(
            name='ResultNotification',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('deleted_at', models.DateTimeField(blank=True, null=True)),
                ('outcome', models.CharField(choices=[('notified', 'แจ้งผลแล้ว'), ('not_notified', 'ไม่ได้แจ้ง')], max_length=20, verbose_name='ผลการแจ้ง')),
                ('reason', models.TextField(blank=True, verbose_name='เหตุผลที่ไม่ได้แจ้ง')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('deleted_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('result_set', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='notifications', to='lab.resultset')),
                ('site', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='core.site')),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'result_notification',
                'ordering': ['pk'],
            },
        ),
        ]),
    ]
