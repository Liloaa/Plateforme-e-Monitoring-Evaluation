"""Couche métier des activités : règles RG1, RG2, RG3, RG6.

Chaque règle est écrite une seule fois ici. Les vues, les imports, les exports
et les alertes appellent ces fonctions.
"""
from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from referentiels.choix import Delai, EtatSaisie, StatutActivite
from referentiels.models import Parametre

from .models import Activite, Saisie, Tache


# --- RG2 : statut automatique --------------------------------------------------

def calculer_statut(activite):
    """Statut = statut associé à l'étape dont la date de réalisation est la plus
    récente ; en cas d'égalité, l'étape d'ordre le plus élevé (comme LOOKUP dans
    Excel). Aucune date : « Non démarrée »."""
    taches = [t for t in activite.taches.select_related("etape") if t.date_realisation]
    if not taches:
        return StatutActivite.NON_DEMARREE
    derniere = max(taches, key=lambda t: (t.date_realisation, t.etape.ordre))
    return derniere.etape.statut_associe


# --- RG3 : indicateur de délai -------------------------------------------------

def calculer_delai(activite, statut=None, aujourd_hui=None):
    statut = statut or activite.statut
    if statut in (StatutActivite.TERMINEE, StatutActivite.ABANDONNEE):
        return Delai.SANS_OBJET
    aujourd_hui = aujourd_hui or date.today()
    en_retard = activite.taches.filter(
        date_prevue__lt=aujourd_hui, date_realisation__isnull=True
    ).exists()
    return Delai.EN_RETARD if en_retard else Delai.DANS_LE_TEMPS


def recalculer(activite, aujourd_hui=None):
    """Recalcule et enregistre statut et délai. Renvoie (ancien, nouveau) statut."""
    ancien = activite.statut
    activite.statut = calculer_statut(activite)
    activite.delai = calculer_delai(activite, activite.statut, aujourd_hui)
    activite.save(update_fields=["statut", "delai"])
    return ancien, activite.statut


ORDRE_STATUT = [
    StatutActivite.NON_DEMARREE, StatutActivite.INITIEE, StatutActivite.DEMARREE,
    StatutActivite.EN_COURS, StatutActivite.TERMINEE,
]


def statut_recule(ancien, nouveau):
    """UC09 A4 : vrai si la saisie fait reculer le statut."""
    if ancien in ORDRE_STATUT and nouveau in ORDRE_STATUT:
        return ORDRE_STATUT.index(nouveau) < ORDRE_STATUT.index(ancien)
    return False


# --- UC07 : génération des tâches ----------------------------------------------

def generer_taches(activite):
    """Crée une tâche par étape du type de l'activité (sans date)."""
    existantes = set(activite.taches.values_list("etape_id", flat=True))
    nouvelles = [
        Tache(activite=activite, etape=e)
        for e in activite.type.etapes.all() if e.id not in existantes
    ]
    Tache.objects.bulk_create(nouvelles)
    return nouvelles


# --- RG6 : justification obligatoire --------------------------------------------

def justification_obligatoire(activite):
    seuil = Decimal(Parametre.lire(activite.programme, Parametre.SEUIL_ECARTS)) / 100
    taux = activite.taux_physique()
    absorption = activite.taux_absorption()
    return (taux is not None and taux < seuil) or (absorption is not None and absorption > 1)


# --- Périmètre (colonne K pour l'AgMo, colonne I pour le Responsable UCP) -------

def activites_visibles(user):
    qs = Activite.objects.filter(archivee=False)
    if user.est_admin_eme:
        return qs
    filtre = Activite.objects.none()
    if user.est_agmo and user.entite_id:
        filtre = filtre | qs.filter(entite_agmo_id=user.entite_id)
    if user.est_responsable_ucp and user.responsable_id:
        filtre = filtre | qs.filter(responsable_pr_id=user.responsable_id)
    return filtre


def peut_saisir(user, activite):
    return activites_visibles(user).filter(pk=activite.pk).exists()


def peut_valider(user, activite):
    return user.est_admin_eme or (
        user.est_responsable_ucp and user.responsable_id == activite.responsable_pr_id
    )


# --- UC09 : saisir la réalisation d'une tâche ----------------------------------

def controler_date_realisation(activite, d, aujourd_hui=None):
    """RG1."""
    aujourd_hui = aujourd_hui or date.today()
    if d is None:
        return
    if d < activite.programme.date_debut:
        raise ValidationError("La date est antérieure au début du programme.")
    if d > aujourd_hui:
        raise ValidationError("La date de réalisation ne peut pas être dans le futur.")


@transaction.atomic
def enregistrer_realisation(user, tache, nouvelle_date, observation="", aujourd_hui=None):
    activite = tache.activite
    if not peut_saisir(user, activite):
        raise PermissionDenied("Activité hors de votre périmètre.")
    controler_date_realisation(activite, nouvelle_date, aujourd_hui)
    validee_directement = peut_valider(user, activite)
    Saisie.objects.create(
        activite=activite, tache=tache, champ="date_realisation",
        ancienne_valeur=str(tache.date_realisation or ""), nouvelle_valeur=str(nouvelle_date or ""),
        auteur=user,
        etat=EtatSaisie.VALIDEE if validee_directement else EtatSaisie.SOUMISE,
        valideur=user if validee_directement else None,
        date_decision=timezone.now() if validee_directement else None,
    )
    tache.date_realisation = nouvelle_date
    if observation:
        tache.observation = observation
    tache.save()
    ancien, nouveau = recalculer(activite, aujourd_hui)
    return {"ancien_statut": ancien, "nouveau_statut": nouveau, "recul": statut_recule(ancien, nouveau)}
