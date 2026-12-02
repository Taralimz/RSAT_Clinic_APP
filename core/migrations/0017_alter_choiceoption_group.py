"""R4a schema."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0016_seed_testing_module'),
    ]

    operations = [
        migrations.AlterField(
            model_name='choiceoption',
            name='group',
            field=models.CharField(choices=[('sex_at_birth', 'เพศกำเนิด'), ('gender_identity', 'อัตลักษณ์ทางเพศ'), ('nationality', 'สัญชาติ'), ('visit_source', 'ที่มาของเคส'), ('kp', 'กลุ่ม KP'), ('specimen_method', 'วิธีเก็บตัวอย่าง'), ('insurance_right', 'สิทธิการรักษา'), ('client_identifier', 'ประเภทตัวระบุ (HN ฯลฯ)')], max_length=30, verbose_name='กลุ่ม'),
        ),
    ]
