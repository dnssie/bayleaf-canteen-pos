from django.apps import AppConfig


class PosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "pos"

    def ready(self):
        # Wire the real (MySQL-backed) store into services.py once Django has finished
        # loading models. Tests inject pos.tests.fakes instead (no Django app registry
        # needed there), so this only runs for the actual running application.
        from . import services, store
        services.set_store(store)
