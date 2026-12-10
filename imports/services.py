"""Service d'import (UC05) : contrôle, enregistrement « tout ou rien », rapport.

Version actuelle : types et étapes (Listes_Taches) et reprise initiale de
Plan-Suivi. La prévisualisation à l'écran viendra avec les vues : ici,
`simuler=True` fait tout le travail puis annule la transaction.
"""
from decimal import Decimal
from pathlib import Path

from django.db import transaction

from activites import services as activites_services
from activites.models import Activite, Tache
from referentiels.models import (
    ElementCout, Entite, EtapeReference, GroupeCout, Intervention, Module, Programme,
    Responsable, TypeActivite,
)

from .lecteurs import LecteurListesTaches, LecteurPlanSuivi
from .models import Import


class Simulation(Exception):
    """Levée pour annuler la transaction d'une simulation."""


class ImportRefuse(Exception):
    pass


def _enregistrer_rapport(type_import, chemin, programme, auteur, nb_lignes, rapport):
    return Import.objects.create(
        type=type_import, programme=programme, nom_fichier=Path(chemin).name, auteur=auteur,
        nb_lignes=nb_lignes, nb_erreurs=len(rapport.get("erreurs", [])), rapport=rapport,
    )


def importer_listes_taches(chemin, auteur=None, simuler=False):
    types = LecteurListesTaches(chemin).lire()
    rapport = {"types": {}, "erreurs": []}
    try:
        with transaction.atomic():
            for t in types:
                type_obj, _ = TypeActivite.objects.update_or_create(code=t["code"], defaults={"libelle": t["libelle"]})
                for e in t["etapes"]:
                    EtapeReference.objects.update_or_create(
                        type=type_obj, ordre=e["ordre"],
                        defaults={"libelle": e["libelle"], "statut_associe": e["statut"]},
                    )
                rapport["types"][t["code"]] = len(t["etapes"])
            nb = sum(rapport["types"].values())
            if simuler:
                raise Simulation
            _enregistrer_rapport("listes_taches", chemin, None, auteur, nb, rapport)
    except Simulation:
        rapport["simulation"] = True
    return rapport


def programme_srps_cs7():
    from datetime import date
    prog, _ = Programme.objects.get_or_create(
        code="SRPS-CS7",
        defaults={"libelle": "SRPS CS7", "date_debut": date(2024, 7, 1), "date_fin": date(2026, 12, 31)},
    )
    return prog


def importer_plan_suivi(chemin, programme=None, auteur=None, simuler=False, aujourd_hui=None):
    """Reprise initiale (UC05, une seule fois à la bascule)."""
    programme = programme or programme_srps_cs7()
    if programme.reprise_terminee:
        raise ImportRefuse("La reprise initiale est désactivée après la bascule (UC05 E4).")
    if not EtapeReference.objects.exists():
        raise ImportRefuse("Importez d'abord les types et étapes (Listes_Taches).")

    lecteur = LecteurPlanSuivi(chemin)
    activites = lecteur.lire_activites()
    taches = lecteur.lire_taches()
    rapport = {"erreurs": lecteur.erreurs, "activites": 0, "taches": 0, "statuts_differents": []}
    if lecteur.erreurs:
        # E2 de UC05 : la confirmation est bloquée tant qu'il reste des erreurs.
        return rapport

    try:
        with transaction.atomic():
            par_code = {}
            for a in activites:
                module, _ = Module.objects.get_or_create(programme=programme, libelle=a["module"])
                intervention, _ = Intervention.objects.get_or_create(module=module, libelle=a["intervention"])
                groupe, _ = GroupeCout.objects.get_or_create(code=a["groupe"]["code"], defaults=a["groupe"])
                element, _ = ElementCout.objects.get_or_create(
                    code=a["element"]["code"], defaults={"libelle": a["element"]["libelle"], "groupe": groupe}
                )
                responsable, _ = Responsable.objects.get_or_create(code=a["responsable_pr"])
                agmo, _ = Entite.objects.get_or_create(sigle=a["entite_agmo"])
                sr = Entite.objects.get_or_create(sigle=a["entite_sr"])[0] if a["entite_sr"] else None
                activite, _ = Activite.objects.update_or_create(
                    programme=programme, code_tom2pro=a["code_tom2pro"],
                    defaults={
                        "code_activite": a["code_activite"], "intitule": a["intitule"],
                        "intervention": intervention, "element_cout": element,
                        "type": TypeActivite.objects.get(code=a["type"]),
                        "responsable_pr": responsable, "entite_agmo": agmo, "entite_sr": sr,
                        "budget_pluriannuel": a["budget_pluriannuel"],
                        "realisation_cumulee": a["realisation_cumulee"],
                        "forecast_reste": a["forecast_reste"],
                        "indicateur_processus": a["indicateur_processus"],
                        "cible_initiale": a["cible"], "cible": a["cible"],
                        "resultat_realise": a["resultat_realise"],
                        "details": a["details"], "cause_ecarts": a["cause_ecarts"],
                        "mesure_attenuation": a["mesure_attenuation"],
                    },
                )
                activites_services.generer_taches(activite)
                par_code[a["code_activite"]] = (activite, a["statut_excel"])
            rapport["activites"] = len(par_code)

            for t in taches:
                activite, _ = par_code.get(t["code_activite"], (None, None))
                if activite is None:
                    rapport["erreurs"].append({"feuille": "Suivi_Tâches", "ligne": t["ligne"],
                                               "message": f"Activité {t['code_activite']} inconnue"})
                    continue
                if t["type"] != activite.type.code:
                    rapport["erreurs"].append({"feuille": "Suivi_Tâches", "ligne": t["ligne"],
                                               "message": "Type de la tâche différent de celui de l'activité"})
                    continue
                Tache.objects.filter(activite=activite, etape__ordre=t["ordre"]).update(
                    date_prevue=t["date_prevue"], date_realisation=t["date_realisation"],
                    observation=t["observation"],
                )
                rapport["taches"] += 1

            for activite, statut_excel in par_code.values():
                activites_services.recalculer(activite, aujourd_hui)
                if statut_excel and activite.statut != statut_excel:
                    rapport["statuts_differents"].append(
                        {"code": activite.code_tom2pro, "excel": statut_excel, "eme": activite.statut}
                    )

            if rapport["erreurs"]:
                raise Simulation  # rien n'est enregistré s'il reste une erreur
            if simuler:
                raise Simulation
            _enregistrer_rapport("plan_suivi", chemin, programme, auteur, len(activites) + len(taches), rapport)
    except Simulation:
        rapport["simulation"] = True
    return rapport
