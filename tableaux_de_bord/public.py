"""Tableau de bord public (rôle « Public ») : chiffres agrégés en lecture seule, sans compte.

Ne montre jamais : le détail d'une activité, un nom de personne, un commentaire, le texte d'une
recommandation, une ligne budgétaire. Publié seulement si l'administrateur l'a activé
(Paramétrage › Paramètres) ; sinon l'administrateur connecté en voit un aperçu.
"""
import json

from django.shortcuts import render

from activites.models import Saisie
from activites.services import est_admin
from imports.models import Import
from recommandations.models import Recommandation
from recommandations import services as rs
from referentiels.choix import EtatSaisie, StatutActivite
from referentiels.models import Parametre, Programme
from rma import services as ms

from .views import calculer


def est_publie(programme):
    return bool(programme) and Parametre.lire(programme, Parametre.VUE_PUBLIQUE) == "1"


def _f(v):
    return round(float(v) * 100, 1) if v is not None else None


def tableau_public(request):
    programme = Programme.objects.order_by("pk").first()
    publie = est_publie(programme)
    apercu = not publie and request.user.is_authenticated and est_admin(request.user)
    if not publie and not apercu:
        return render(request, "public/non_publie.html", status=200)

    activites, t, tableaux, _ = calculer({})
    modules = [{"libelle": l["libelle"], "ind": l["ind"]} for l in tableaux[0]["lignes"]]

    recos = list(Recommandation.objects.filter(archivee=False).select_related("axe", "lead"))
    sr = rs.synthese(recos)

    periodes = ms.periodes_disponibles()
    rma = None
    if periodes:
        p = {"debut": periodes[max(0, len(periodes) - 12)], "fin": periodes[-1]}
        qs = ms.filtrer(p)
        regions = ms.par_region(qs)
        districts = ms.par_district(qs)
        mois = ms.par_mois(qs)
        rma = {
            "total": ms.total(qs), "regions": regions, "debut": ms.libelle_mois(p["debut"]), "fin": ms.libelle_mois(p["fin"]),
            "carte_json": json.dumps({
                "regions": {r["pcode"]: {"nom": r["nom"], "c": _f(r["completude"]), "p": _f(r["promptitude"]),
                                         "recu": r["recu"], "attendu": r["attendu"]} for r in regions},
                "districts": {d["pcode"]: {"nom": d["nom"], "region": d["region"], "c": _f(d["completude"]),
                                           "p": _f(d["promptitude"]), "recu": d["recu"], "attendu": d["attendu"],
                                           "x": d["x"], "y": d["y"]} for d in districts},
                "region": ""}),
            "courbe_json": json.dumps({"libelles": [m["libelle"] for m in mois],
                                       "completude": [_f(m["completude"]) for m in mois],
                                       "promptitude": [_f(m["promptitude"]) for m in mois]}, ensure_ascii=False),
        }

    repartitions = {
        "statuts": {"libelles": [l for _, l in StatutActivite.choices],
                    "valeurs": [t["par_statut"].get(c, 0) for c, _ in StatutActivite.choices]},
        "reco_statut": {"libelles": [l for _, l, _ in sr["par_statut"]], "valeurs": [n for _, _, n in sr["par_statut"]]},
        "reco_axe": {"libelles": [a for a, _ in sr["par_axe"]], "valeurs": [n for _, n in sr["par_axe"]]},
    }
    return render(request, "public/tableau.html", {
        "programme": programme, "apercu": apercu, "t": t, "modules": modules, "sr": sr, "rma": rma,
        "repartitions_json": json.dumps(repartitions, ensure_ascii=False),
        "en_attente": Saisie.objects.filter(etat=EtatSaisie.SOUMISE, activite__archivee=False).count(),
        "maj_rma": Import.objects.filter(type="rma").order_by("-date").first(),
    })
