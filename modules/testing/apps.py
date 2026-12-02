from django.apps import AppConfig

MODULE_CODE = "testing"


class TestingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "modules.testing"
    label = "testing"

    def ready(self):
        from core.modules import ModuleSpec, register
        from core.permissions import Perm
        from modules.testing.notification import before_close

        register(ModuleSpec(MODULE_CODE, Perm.COUNSELING_RECORD, before_close=before_close))
