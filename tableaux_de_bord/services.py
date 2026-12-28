"""Indicateurs des feuilles Dashboard, Statut et Forecast Cloture.

Les formules sont celles d'Excel, pour que e-M&E affiche les mêmes chiffres.
"""
from collections import defaultdict
from decimal import Decimal

from referentiels.choix import StatutActivite


def _ratio(a, b):
    return (a / b) if b else None


def indicateurs(activites):
    """Ligne « Total » du Dashboard et du Forecast Cloture pour un ensemble d'activités."""
    activites = list(activites)
    budget = sum((a.budget_pluriannuel for a in activites), Decimal("0"))
    realisation = sum((a.realisation_cumulee for a in activites), Decimal("0"))
    restant = sum((a.budget_restant() for a in activites), Decimal("0"))
    engagement = sum((a.engagement for a in activites), Decimal("0"))
    previsionnel = sum((a.realisation_previsionnelle() for a in activites), Decimal("0"))
    nb = len(activites)
    par_statut = defaultdict(int)
    for a in activites:
        par_statut[a.statut] += 1
    terminees = par_statut[StatutActivite.TERMINEE]
    abandonnees = par_statut[StatutActivite.ABANDONNEE]
    cloturees = terminees + abandonnees  # « ACTIVITE TERMINEE » d'Excel
    absorption = _ratio(realisation, budget)
    taux_cloture = _ratio(Decimal(cloturees), Decimal(nb))
    return {
        "budget_pluriannuel": budget,
        "realisation_cumulee": realisation,
        "taux_absorption": absorption,
        "budget_restant": restant,
        "engagement": engagement,
        "nombre_activites": nb,
        "terminees": terminees,
        "abandonnees": abandonnees,
        "cloturees": cloturees,
        "restantes": nb - cloturees,
        "taux_cloture": taux_cloture,
        # Indicateur composite d'Excel (Dashboard L5) : % réalisation physique × % absorption.
        "performance": (taux_cloture * absorption) if (taux_cloture is not None and absorption is not None) else None,
        "realisation_previsionnelle": previsionnel,
        "absorption_previsionnelle": _ratio(previsionnel, budget),
        "reliquat": budget - previsionnel,
        "par_statut": dict(par_statut),
    }


AXES = {
    "module": lambda a: a.intervention.module.libelle,
    "groupe_cout": lambda a: str(a.element_cout.groupe),
    "agmo": lambda a: a.entite_agmo.sigle,
    "responsable": lambda a: a.responsable_pr.code,
}


def indicateurs_par_axe(activites, axe):
    """Tableaux par Module, Groupe de coût, AGMO et Responsable UCP."""
    groupes = defaultdict(list)
    for a in activites:
        groupes[AXES[axe](a)].append(a)
    return {cle: indicateurs(liste) for cle, liste in sorted(groupes.items())}


def taux_physique_pondere(activites):
    """Formule du cahier des charges : Σ (S/R) × budget de l'activité / budget du module,
    calculée sur les seules activités dont le résultat est renseigné."""
    activites = [a for a in activites if a.taux_physique() is not None]
    budget = sum((a.budget_pluriannuel for a in activites), Decimal("0"))
    if not budget:
        return None
    return sum((a.taux_physique() * a.budget_pluriannuel for a in activites), Decimal("0")) / budget
