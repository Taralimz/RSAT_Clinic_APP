"""R2b schema: generic visit status, service record step and step events."""

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0016_seed_testing_module'),
        ('visits', '0008_riskassessment_service_record_required'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='servicerecord',
            name='step',
            field=models.CharField(blank=True, default='', max_length=30, verbose_name='ขั้นตอน'),
        ),
        migrations.AlterField(
            model_name='visit',
            name='status',
            field=models.CharField(choices=[('waiting', 'รอรับบริการ'), ('in_service', 'กำลังรับบริการ'), ('done', 'เสร็จ'), ('left', 'ออกก่อนรับบริการ')], max_length=20, verbose_name='สถานะ'),
        ),
        migrations.AlterField(
            model_name='visitevent',
            name='status',
            field=models.CharField(choices=[('waiting', 'รอรับบริการ'), ('in_service', 'กำลังรับบริการ'), ('done', 'เสร็จ'), ('left', 'ออกก่อนรับบริการ')], max_length=20, verbose_name='สถานะ'),
        ),
        migrations.CreateModel(
            name='ServiceStepEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('deleted_at', models.DateTimeField(blank=True, null=True)),
                ('step', models.CharField(max_length=30, verbose_name='ขั้นตอน')),
                ('at', models.DateTimeField(default=django.utils.timezone.now, verbose_name='เวลา')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('deleted_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('service_record', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='step_events', to='visits.servicerecord')),
                ('site', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='core.site')),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'db_table': 'service_step_event',
                'ordering': ['at', 'pk'],
            },
        ),
    ]
