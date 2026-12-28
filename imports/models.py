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


class TacheFond(models.Model):
    """Travail long exécuté hors de la page web par `python manage.py executer_taches`
    (import RMA, alertes du lundi). Remplace Celery : rien d'autre à installer, Windows compris."""
    CONTROLE_RMA, IMPORT_RMA, ALERTES = "controle_rma", "import_rma", "alertes"
    CONTROLE_GC7, IMPORT_GC7 = "controle_gc7", "import_gc7"
    IMPORTS = {CONTROLE_RMA: IMPORT_RMA, CONTROLE_GC7: IMPORT_GC7}
    TYPES = [(CONTROLE_GC7, "Contrôle d'un fichier GC7"), (IMPORT_GC7, "Import GC7"),
             (CONTROLE_RMA, "Contrôle d'un fichier RMA"), (IMPORT_RMA, "Import RMA"), (ALERTES, "Alertes du lundi")]
    EN_ATTENTE, EN_COURS, TERMINEE, ECHEC = "en_attente", "en_cours", "terminee", "echec"
    ETATS = [(EN_ATTENTE, "En attente"), (EN_COURS, "En cours"), (TERMINEE, "Terminée"), (ECHEC, "Échec")]
    type = models.CharField(max_length=20, choices=TYPES)
    etat = models.CharField(max_length=12, choices=ETATS, default=EN_ATTENTE)
    parametres = models.JSONField(default=dict, blank=True)
    rapport = models.JSONField(default=dict, blank=True)
    message = models.TextField(blank=True)
    cree_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    date_creation = models.DateTimeField(auto_now_add=True)
    date_debut = models.DateTimeField(null=True, blank=True)
    date_fin = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date_creation"]

    @property
    def active(self):
        return self.etat in (self.EN_ATTENTE, self.EN_COURS)


class EtatExecuteur(models.Model):
    """Une seule ligne : dernière activité de la commande executer_taches (pour savoir si elle tourne)."""
    derniere_activite = models.DateTimeField()
