from django.apps import AppConfig


class FollowupConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "followup"

    def ready(self):
        from core.events import subscribe
        from followup.appointments import attend_on_service_started
        from followup.linkage import on_service_started
        from followup.services import on_first_notification

        # Published by a testing module the first time a result's notification is recorded.
        subscribe("testing.first_notification", on_first_notification)
        # Internal referrals close when the target module starts a service (D82).
        subscribe("service_record.started", on_service_started)
        # Coming for a service closes its appointment around that date (D83).
        subscribe("service_record.started", attend_on_service_started)
