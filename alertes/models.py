"""Alertes envoyées (UC19) : évite d'envoyer deux fois la même alerte le même jour."""
from django.conf import settings
from django.db import models


class AlerteEnvoyee(models.Model):
    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    date = models.DateField()
    contenu = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["destinataire", "date"], name="alerte_unique")]


class AlerteEcheance(models.Model):
    """Cahier des charges, ch. 7 : un e-mail par échéance (tâche ou recommandation) et par destinataire,
    au plus une fois par semaine. `cle` = « tache:<id> » ou « reco:<id> »."""
    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alertes_echeance")
    cle = models.CharField(max_length=30)
    date = models.DateField()
    objet = models.CharField(max_length=200)

    class Meta:
        ordering = ["-date", "cle"]
        constraints = [models.UniqueConstraint(fields=["destinataire", "cle", "date"], name="alerte_echeance_unique")]
        indexes = [models.Index(fields=["destinataire", "cle", "date"])]
