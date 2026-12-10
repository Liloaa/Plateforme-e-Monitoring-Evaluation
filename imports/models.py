"""Historique des imports (UC05)."""
from django.conf import settings
from django.db import models

from referentiels.models import Programme


class Import(models.Model):
    TYPES = [
        ("listes_taches", "Types et étapes (Listes_Taches)"),
        ("plan_suivi", "Reprise Plan-Suivi-SRPS-CS7"),
        ("gc7", "Budget GC7"),
        ("rma", "RMA"),
        ("recommandations", "Recommandations"),
        ("admin", "Découpage administratif"),
    ]
    type = models.CharField(max_length=20, choices=TYPES)
    programme = models.ForeignKey(Programme, null=True, blank=True, on_delete=models.PROTECT)
    nom_fichier = models.CharField(max_length=255)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    date = models.DateTimeField(auto_now_add=True)
    nb_lignes = models.PositiveIntegerField(default=0)
    nb_erreurs = models.PositiveIntegerField(default=0)
    rapport = models.JSONField(default=dict)
