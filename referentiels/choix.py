"""Énumérations du diagramme de classes (TextChoices Django)."""
from django.db import models


class StatutActivite(models.TextChoices):
    NON_DEMARREE = "Non démarrée", "Non démarrée"
    INITIEE = "Initiée", "Initiée"
    DEMARREE = "Démarrée", "Démarrée"
    EN_COURS = "En cours", "En cours"
    TERMINEE = "Terminée", "Terminée"
    ABANDONNEE = "Abandonnée", "Abandonnée"


class Delai(models.TextChoices):
    DANS_LE_TEMPS = "Dans le temps", "Dans le temps"
    EN_RETARD = "En retard", "En retard"
    SANS_OBJET = "Sans objet", "Sans objet"


class EtatSaisie(models.TextChoices):
    SOUMISE = "Soumise", "Soumise"
    VALIDEE = "Validée", "Validée"
    RENVOYEE = "Renvoyée", "Renvoyée"


class StatutRecommandation(models.TextChoices):
    NON_DEMARRE = "Non démarré", "Non démarré"
    EN_COURS = "En cours", "En cours"
    REALISE = "Réalisé", "Réalisé"
    EN_RETARD = "En retard", "En retard"
    REPORTE = "Reporté", "Reporté"


class Urgence(models.TextChoices):
    EN_RETARD = "En retard", "En retard"
    URGENT = "Urgent (≤30j)", "Urgent (≤30j)"
    A_VENIR = "À venir", "À venir"
    CONTINU = "Continu / Sans échéance", "Continu / Sans échéance"


class EtatCompte(models.TextChoices):
    EN_ATTENTE = "En attente", "En attente"
    ACTIF = "Actif", "Actif"
    REFUSE = "Refusé", "Refusé"
    DESACTIVE = "Désactivé", "Désactivé"


class Role(models.TextChoices):
    ADMINISTRATEUR = "Administrateur", "Administrateur"
    AGMO = "AgMo", "AgMo"
    RESPONSABLE_UCP = "Responsable UCP", "Responsable UCP"
    PUBLIC = "Public", "Public"
