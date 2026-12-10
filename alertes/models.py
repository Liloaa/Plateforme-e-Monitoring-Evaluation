"""Alertes envoyées (UC19) : évite d'envoyer deux fois la même alerte le même jour."""
from django.conf import settings
from django.db import models


class AlerteEnvoyee(models.Model):
    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    date = models.DateField()
    contenu = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["destinataire", "date"], name="alerte_unique")]
