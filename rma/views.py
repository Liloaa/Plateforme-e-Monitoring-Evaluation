"""Écran RMA : complétude et promptitude par région, district et mois, avec la carte des 24 régions."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from imports.models import Import

from . import services
from .models import ZoneAdmin


def _f(v):
    return round(float(v) * 100, 1) if v is not None else None


@login_required
def tableau(request):
    periodes = services.periodes_disponibles()
    p = {k: request.GET.get(k, "") for k in ("niveau", "type", "debut", "fin", "region", "district", "commune")}
    if periodes and not p["debut"] and not p["fin"]:
        # Par défaut : les 12 derniers mois disponibles.
        p["debut"], p["fin"] = periodes[max(0, len(periodes) - 12)], periodes[-1]
    qs = services.filtrer(p)
    district = ZoneAdmin.objects.filter(niveau=2, pcode=p["district"]).select_related("parent").first() if p["district"] else None
    commune = ZoneAdmin.objects.filter(niveau=3, pcode=p["commune"], parent=district).first() if p["commune"] and district else None
    if district:
        p["region"] = district.parent.pcode  # la région vient toujours du district (RG11)
    if not commune:
        p["commune"] = ""
    region = ZoneAdmin.objects.filter(niveau=1, pcode=p["region"]).first() if p["region"] else None
    regions = services.par_region(services.filtrer({**p, "region": ""}))
    districts = services.par_district(qs, region=p["region"] or None)
    communes = services.par_commune(services.filtrer({**p, "commune": ""}), district.pcode) if district else []
    structures = services.positionner_fokontany(services.par_structure(qs), commune.pcode) if commune else []
    mois = services.par_mois(qs)
    carte = {
        "regions": {r["pcode"]: {"nom": r["nom"], "c": _f(r["completude"]), "p": _f(r["promptitude"]),
                                 "recu": r["recu"], "attendu": r["attendu"]} for r in regions},
        "districts": {d["pcode"]: {"nom": d["nom"], "region": d["region"], "c": _f(d["completude"]),
                                   "p": _f(d["promptitude"]), "recu": d["recu"], "attendu": d["attendu"],
                                   "x": d["x"], "y": d["y"]} for d in services.par_district(services.filtrer({**p, "region": ""}))},
        "region": p["region"],
        "district": p["district"] if district else "",
        "communes": {c["pcode"]: {"nom": c["nom"], "x": c["x"], "y": c["y"], "c": _f(c["completude"]),
                                  "p": _f(c["promptitude"]), "recu": c["recu"], "attendu": c["attendu"]}
                     for c in communes if c["pcode"]} if district else {},
        "commune": p["commune"],
        "fokontany": [{"nom": x["nom"], "pcode": x.get("pcode_officiel"), "x": x["x"], "y": x["y"], "c": _f(x["completude"]), "p": _f(x["promptitude"]),
                       "recu": x["recu"], "attendu": x["attendu"], "approche": x["position"] == "approchée"}
                      for x in structures if x["x"] is not None],
    }
    courbe = {"libelles": [m["libelle"] for m in mois], "completude": [_f(m["completude"]) for m in mois],
              "promptitude": [_f(m["promptitude"]) for m in mois]}
    return render(request, "rma/tableau.html", {
        "p": p, "periodes": [(x, services.libelle_mois(x)) for x in periodes], "niveaux": services.NIVEAUX,
        "t": services.total(qs), "regions": regions, "districts": districts, "region": region,
        "district": district, "commune": commune, "communes": communes, "structures": structures,
        "nb_positionnes": sum(1 for x in structures if x["x"] is not None),
        "nb_fokontany": sum(1 for x in structures if x["niveau"] == "communautaire"),
        "base_qs": "&".join(f"{k}={p[k]}" for k in ("niveau", "type", "debut", "fin") if p[k]),
        "difficiles": services.structures_en_difficulte(qs),
        "carte": carte, "courbe": courbe,
        "libelle_debut": services.libelle_mois(p["debut"]), "libelle_fin": services.libelle_mois(p["fin"]),
        "dernier_import": Import.objects.filter(type="rma").order_by("-date").first(),
    })
