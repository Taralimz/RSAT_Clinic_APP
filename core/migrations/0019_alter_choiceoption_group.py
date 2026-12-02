"""Choice group for appointment contact channels (R4c)."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0018_seed_identifier_kinds'),
    ]

    operations = [
        migrations.AlterField(
            model_name='choiceoption',
            name='group',
            field=models.CharField(choices=[('sex_at_birth', 'เพศกำเนิด'), ('gender_identity', 'อัตลักษณ์ทางเพศ'), ('nationality', 'สัญชาติ'), ('visit_source', 'ที่มาของเคส'), ('kp', 'กลุ่ม KP'), ('specimen_method', 'วิธีเก็บตัวอย่าง'), ('insurance_right', 'สิทธิการรักษา'), ('client_identifier', 'ประเภทตัวระบุ (HN ฯลฯ)'), ('contact_channel', 'ช่องทางติดตามนัด')], max_length=30, verbose_name='กลุ่ม'),
        ),
    ]
