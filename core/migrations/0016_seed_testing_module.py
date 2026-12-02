from django.db import migrations

CODE = "testing"


def seed(apps, schema_editor):
    module_model = apps.get_model("core", "ServiceModule")
    site_model = apps.get_model("core", "Site")
    link_model = apps.get_model("core", "SiteServiceModule")
    module, _ = module_model.objects.get_or_create(
        code=CODE,
        defaults={
            "name": "ตรวจคัดกรอง HIV/STIs",
            "kind": "episodic",
            "sensitivity": "clinical",
            "sort_order": 10,
        },
    )
    # Every site already open offered testing before modules existed, so keep it on.
    for site in site_model.objects.filter(deleted_at__isnull=True):
        if not link_model.objects.filter(site=site, module=module, deleted_at__isnull=True).exists():
            link_model.objects.create(site=site, module=module)


class Migration(migrations.Migration):
    dependencies = [("core", "0015_lock_domain_event")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
