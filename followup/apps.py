from django.apps import AppConfig


class FollowupConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "followup"

    def ready(self):
        from core.events import subscribe
        from followup.services import on_first_notification

        # Published by a testing module the first time a result's notification is recorded.
        subscribe("testing.first_notification", on_first_notification)
