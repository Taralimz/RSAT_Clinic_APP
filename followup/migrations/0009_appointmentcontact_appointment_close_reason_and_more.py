"""R4c schema: appointments per service, follow-up contacts."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('clients', '0004_backfill_insurance_right'),
        ('core', '0019_alter_choiceoption_group'),
        ('followup', '0008_backfill_referral_source'),
        ('visits', '0010_move_testing_steps_to_service_records'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AppointmentContact',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('deleted_at', models.DateTimeField(blank=True, null=True)),
                ('contacted_on', models.DateField(verbose_name='วันที่ติดต่อ')),
                ('channel', models.CharField(max_length=50, verbose_name='ช่องทาง')),
                ('reached', models.BooleanField(verbose_name='ติดต่อได้')),
                ('note', models.TextField(blank=True, verbose_name='หมายเหตุ (ห้ามใส่ชื่อหรือเลขบัตร)')),
            ],
            options={
                'db_table': 'appointment_contact',
                'ordering': ['contacted_on', 'pk'],
            },
        ),
        migrations.AddField(
            model_name='appointment',
            name='close_reason',
            field=models.TextField(blank=True, verbose_name='เหตุผล'),
        ),
        migrations.AddField(
            model_name='appointment',
            name='closed_on',
            field=models.DateField(blank=True, null=True, verbose_name='วันที่ปิดนัด'),
        ),
        migrations.AddField(
            model_name='appointment',
            name='episode',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='appointments', to='visits.serviceepisode'),
        ),
        migrations.AddField(
            model_name='appointment',
            name='module',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='core.servicemodule', verbose_name='บริการ'),
        ),
        migrations.AddField(
            model_name='appointment',
            name='note',
            field=models.TextField(blank=True, verbose_name='หมายเหตุ'),
        ),
        migrations.AddField(
            model_name='appointment',
            name='rescheduled_to',
            field=models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='rescheduled_from', to='followup.appointment'),
        ),
        migrations.AddIndex(
            model_name='appointment',
            index=models.Index(fields=['site', 'status', 'due_date'], name='appointment_site_id_5a391d_idx'),
        ),
        migrations.AddField(
            model_name='appointmentcontact',
            name='appointment',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='contacts', to='followup.appointment'),
        ),
        migrations.AddField(
            model_name='appointmentcontact',
            name='created_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='appointmentcontact',
            name='deleted_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='appointmentcontact',
            name='site',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='+', to='core.site'),
        ),
        migrations.AddField(
            model_name='appointmentcontact',
            name='updated_by',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
    ]
