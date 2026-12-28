"""Exécution des tâches de fond (voir imports.models.TacheFond)."""
import traceback
from datetime import timedelta
from pathlib import Path

from django.utils import timezone

from .models import EtatExecuteur, TacheFond

HEURE_ALERTES = 8  # lundi 8 h (heure de Madagascar)


def executeur_actif():
    e = EtatExecuteur.objects.first()
    return bool(e and e.derniere_activite > timezone.now() - timedelta(seconds=30))


def signaler_activite():
    EtatExecuteur.objects.update_or_create(pk=1, defaults={"derniere_activite": timezone.now()})


def creer(type_, user=None, **parametres):
    return TacheFond.objects.create(type=type_, cree_par=user, parametres=parametres)


def _controle_rma(t):
    from .services import importer_rma
    return importer_rma(t.parametres["chemin"], auteur=t.cree_par, simuler=True)


def _import_rma(t):
    from .services import importer_rma
    rapport = importer_rma(t.parametres["chemin"], auteur=t.cree_par)
    if not rapport["erreurs"]:
        Path(t.parametres["chemin"]).unlink(missing_ok=True)
        # Garder le nom d'origine du fichier (pas le nom technique du dépôt).
        from .models import Import
        dernier = Import.objects.filter(type="rma").order_by("-date").first()
        if dernier and t.parametres.get("nom"):
            dernier.nom_fichier = t.parametres["nom"][:255]
            dernier.save(update_fields=["nom_fichier"])
    return rapport


def _gc7(t):
    from referentiels.models import Programme
    from .services import importer_gc7

    params = t.parametres
    programme = Programme.objects.get(pk=params["programme"])
    simulation = t.type == TacheFond.CONTROLE_GC7
    rapport = importer_gc7(params["chemin"], programme=programme, auteur=t.cree_par,
                           simuler=simulation, nom_fichier=params["nom"])
    if not simulation or rapport["erreurs"]:
        try:
            Path(params["chemin"]).unlink(missing_ok=True)
        except OSError:
            rapport["avertissements"].append("La copie temporaire du fichier reste à supprimer.")
    return rapport


def _alertes(t):
    from alertes.services import envoyer_alertes
    return envoyer_alertes(forcer=t.parametres.get("forcer", False))


FONCTIONS = {TacheFond.CONTROLE_GC7: _gc7, TacheFond.IMPORT_GC7: _gc7,
             TacheFond.CONTROLE_RMA: _controle_rma, TacheFond.IMPORT_RMA: _import_rma, TacheFond.ALERTES: _alertes}


def executer(tache):
    """Prend la tâche (si personne ne l'a prise) et l'exécute. Renvoie True si elle a été exécutée."""
    if not TacheFond.objects.filter(pk=tache.pk, etat=TacheFond.EN_ATTENTE).update(
            etat=TacheFond.EN_COURS, date_debut=timezone.now()):
        return False
    tache.refresh_from_db()
    try:
        tache.rapport = _json(FONCTIONS[tache.type](tache))
        tache.etat = TacheFond.ECHEC if tache.rapport.get("erreurs") and tache.type in TacheFond.IMPORTS.values() else TacheFond.TERMINEE
    except Exception as e:
        tache.etat = TacheFond.ECHEC
        tache.message = f"{e.__class__.__name__} : {e}"
        tache.rapport = {"trace": traceback.format_exc()[-3000:]}
    tache.date_fin = timezone.now()
    tache.save()
    return True


def _json(valeur):
    import json
    return json.loads(json.dumps(valeur, default=str))


def planifier(maintenant=None):
    """Lundi à partir de 8 h : crée la tâche des alertes de la semaine si elle n'existe pas encore.
    Rattrapage : si l'ordinateur (Docker) était éteint le lundi, les alertes partent dès qu'il redémarre dans la
    semaine. Une seule fois par semaine dans tous les cas."""
    maintenant = timezone.localtime(maintenant or timezone.now())
    if maintenant.isoweekday() == 1 and maintenant.hour < HEURE_ALERTES:
        return None
    semaine = maintenant.strftime("%G-S%V")
    if TacheFond.objects.filter(type=TacheFond.ALERTES, parametres__semaine=semaine).exists():
        return None
    return creer(TacheFond.ALERTES, semaine=semaine)


def traiter_file():
    """Exécute toutes les tâches en attente, de la plus ancienne à la plus récente."""
    n = 0
    for t in TacheFond.objects.filter(etat=TacheFond.EN_ATTENTE).order_by("date_creation"):
        n += executer(t)
    return n
