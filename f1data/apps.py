from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class F1DataConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "f1data"
    verbose_name = _("Данные F1")
