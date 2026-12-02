"""R4b schema: generic referral (source service record, internal target module)."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('clients', '0004_backfill_insurance_right'),
        ('core', '0018_seed_identifier_kinds'),
        ('followup', '0006_remove_referral_insurance_right'),
        ('lab', '0005_laborder_service_record_required'),
        ('visits', '0010_move_testing_steps_to_service_records'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='referral',
            name='source_service_record',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='referrals_out', to='visits.servicerecord', verbose_name='บริการต้นทาง'),
        ),
        migrations.AddField(
            model_name='referral',
            name='target_module',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='core.servicemodule', verbose_name='บริการปลายทางภายใน'),
        ),
        migrations.AlterField(
            model_name='referral',
            name='status',
            field=models.CharField(choices=[('pending', 'รอส่งต่อ'), ('sent', 'ส่งแล้ว'), ('arrived', 'ถึงปลายทาง'), ('treatment_started', 'เริ่มรักษา/รับบริการแล้ว'), ('lost', 'หายจากการติดตาม'), ('refused', 'ปฏิเสธ')], default='pending', max_length=20, verbose_name='สถานะ'),
        ),
        migrations.AlterField(
            model_name='referral',
            name='treatment_started_on',
            field=models.DateField(blank=True, null=True, verbose_name='วันเริ่มรักษา/รับบริการ'),
        ),
        migrations.AlterField(
            model_name='referral',
            name='visit',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='referrals', to='visits.visit'),
        ),
        migrations.AlterField(
            model_name='referralevent',
            name='from_status',
            field=models.CharField(choices=[('pending', 'รอส่งต่อ'), ('sent', 'ส่งแล้ว'), ('arrived', 'ถึงปลายทาง'), ('treatment_started', 'เริ่มรักษา/รับบริการแล้ว'), ('lost', 'หายจากการติดตาม'), ('refused', 'ปฏิเสธ')], max_length=20, verbose_name='จากสถานะ'),
        ),
        migrations.AlterField(
            model_name='referralevent',
            name='to_status',
            field=models.CharField(choices=[('pending', 'รอส่งต่อ'), ('sent', 'ส่งแล้ว'), ('arrived', 'ถึงปลายทาง'), ('treatment_started', 'เริ่มรักษา/รับบริการแล้ว'), ('lost', 'หายจากการติดตาม'), ('refused', 'ปฏิเสธ')], max_length=20, verbose_name='เป็นสถานะ'),
        ),
        migrations.AddConstraint(
            model_name='referral',
            constraint=models.CheckConstraint(condition=models.Q(('facility__isnull', True), ('target_module__isnull', True), _connector='OR'), name='referral_external_or_internal'),
        ),
    ]
