"""R4c data: contact channels to start with, and the service of existing appointments.

Existing appointments were all made by testing follow-up rules (M5), so each takes
the module of its visit's service record. Channels are editable on the options page.
"""
from django.db import migrations

CHANNELS = [
    ("phone", "โทรศัพท์"),
    ("line", "LINE"),
    ("sms", "SMS"),
    ("in_person", "พบตัว"),
    ("other", "อื่น ๆ"),
]


def forward(apps, schema_editor):
    option = apps.get_model("core", "ChoiceOption")
    for order, (code, label) in enumerate(CHANNELS):
        option.objects.get_or_create(
            group="contact_channel", code=code, defaults={"label": label, "sort_order": order}
        )
    appointment_model = apps.get_model("followup", "Appointment")
    record_model = apps.get_model("visits", "ServiceRecord")
    pending = appointment_model.objects.filter(module__isnull=True, visit__isnull=False)
    for appointment in pending:
        record = (
            record_model.objects.filter(encounter_id=appointment.visit_id)
            .exclude(status="cancelled")
            .order_by("pk")
            .first()
        )
        if record is not None:
            appointment.module_id = record.module_id
            appointment.save(update_fields=["module"])


class Migration(migrations.Migration):
    dependencies = [
        ("followup", "0009_appointmentcontact_appointment_close_reason_and_more"),
        ("core", "0019_alter_choiceoption_group"),
        ("visits", "0010_move_testing_steps_to_service_records"),
    ]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
