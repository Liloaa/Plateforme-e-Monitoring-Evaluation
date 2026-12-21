"""Indicateurs RMA (complétude et promptitude des rapports mensuels).

Complétude = rapports reçus / rapports attendus.
Promptitude = rapports reçus à temps / rapports attendus (définition DHIS2 « reporting rate on time »).
RG11 : la région vient toujours du district (code P), jamais de la colonne REGION du fichier.
"""
import re
from decimal import Decimal

from django.db.models import Sum

from .models import RapportRMA, ZoneAdmin

NIVEAUX = {"communautaire": "Communautaire (fokontany)", "csb": "Formations sanitaires (CSB, FSBP)"}
COULEURS_CARTE = (("rouge", "Rouge (< 30 %)"), ("jaune", "Jaune (30 à moins de 60 %)"),
                  ("bleu", "Bleu (60 à 95 %)"), ("vert", "Vert (> 95 %)"))


def libelle_mois(periode):
    mois = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
    return f"{mois[int(periode[4:]) - 1]} {periode[:4]}" if periode and len(periode) == 6 else periode


def periodes_disponibles():
    return list(RapportRMA.objects.values_list("periode", flat=True).distinct().order_by("periode"))


def selection(params, periodes):
    """Période et géographie partagées entre l'écran et le classeur."""
    p = {k: params.get(k, "") for k in ("niveau", "type", "debut", "fin", "region", "district", "commune", "couleur")}
    for cle in ("debut", "fin"):
        if not re.fullmatch(r"20\d{2}(0[1-9]|1[0-2])", p[cle]):
            p[cle] = ""
    if periodes and not p["debut"] and not p["fin"]:
        p["debut"], p["fin"] = periodes[max(0, len(periodes) - 12)], periodes[-1]
    region = ZoneAdmin.objects.filter(niveau=1, pcode=p["region"]).first() if p["region"] else None
    districts = ZoneAdmin.objects.filter(niveau=2, parent=region) if region else ZoneAdmin.objects.filter(niveau=2)
    district = districts.filter(pcode=p["district"]).select_related("parent").first() if p["district"] else None
    if district:
        region = district.parent
    commune = ZoneAdmin.objects.filter(niveau=3, pcode=p["commune"], parent=district).first() if district and p["commune"] else None
    p.update({"region": region.pcode if region else "", "district": district.pcode if district else "",
              "commune": commune.pcode if commune else ""})
    if p["couleur"] not in dict(COULEURS_CARTE):
        p["couleur"] = ""
    return p, region, district, commune


def filtrer(params):
    qs = RapportRMA.objects.all()
    if params.get("niveau") in NIVEAUX:
        qs = qs.filter(niveau=params["niveau"])
    if params.get("type") in ("CSB", "FSBP"):
        qs = qs.filter(niveau="csb", type_structure=params["type"])
    if params.get("debut"):
        qs = qs.filter(periode__gte=params["debut"])
    if params.get("fin"):
        qs = qs.filter(periode__lte=params["fin"])
    if params.get("region"):
        qs = qs.filter(district__parent__pcode=params["region"])
    if params.get("district"):
        qs = qs.filter(district__pcode=params["district"])
    if params.get("commune"):
        qs = qs.filter(zone__pcode=params["commune"])
    return qs


def _taux(n, d):
    return (Decimal(n) / Decimal(d)) if d else None


def _ligne(attendu=0, recu=0, a_temps=0, **autres):
    attendu, recu, a_temps = attendu or 0, recu or 0, a_temps or 0
    return {**autres, "attendu": attendu, "recu": recu, "a_temps": a_temps,
            "completude": _taux(recu, attendu), "promptitude": _taux(a_temps, attendu)}


SOMMES = {"attendu": Sum("attendu"), "recu": Sum("recu"), "a_temps": Sum("a_temps")}


def total(qs):
    return _ligne(**qs.aggregate(**SOMMES))


def couverture_communes(qs, params):
    """Part des communes officielles de la zone ayant au moins un rapport reçu dans la sélection."""
    communes = ZoneAdmin.objects.filter(niveau=3)
    if params.get("region"):
        communes = communes.filter(parent__parent__pcode=params["region"])
    if params.get("district"):
        communes = communes.filter(parent__pcode=params["district"])
    if params.get("commune"):
        communes = communes.filter(pcode=params["commune"])
    total = communes.count()
    couvertes = qs.filter(zone__in=communes, recu__gt=0).values("zone_id").distinct().count()
    return {"communes": total, "couvertes": couvertes, "taux": _taux(couvertes, total)}


def par_region(qs):
    lignes = {r["district__parent__pcode"]: r for r in qs.values("district__parent__pcode").annotate(**SOMMES)}
    regions = ZoneAdmin.objects.filter(niveau=1).order_by("nom")
    return [_ligne(**{k: v for k, v in lignes.get(z.pcode, {}).items() if k in SOMMES},
                   pcode=z.pcode, nom=z.nom, vide=z.pcode not in lignes) for z in regions]


def par_district(qs, region=None):
    lignes = {r["district__pcode"]: r for r in qs.values("district__pcode").annotate(**SOMMES)}
    districts = ZoneAdmin.objects.filter(niveau=2).select_related("parent").order_by("parent__nom", "nom")
    if region:
        districts = districts.filter(parent__pcode=region)
    return [_ligne(**{k: v for k, v in lignes.get(z.pcode, {}).items() if k in SOMMES},
                   pcode=z.pcode, nom=z.nom, region=z.parent.pcode, nom_region=z.parent.nom, x=z.x, y=z.y,
                   vide=z.pcode not in lignes) for z in districts]


def par_mois(qs):
    return [_ligne(**{k: v for k, v in r.items() if k in SOMMES}, periode=r["periode"],
                   libelle=libelle_mois(r["periode"]))
            for r in qs.values("periode").annotate(**SOMMES).order_by("periode")]


def structures_en_difficulte(qs, limite=20):
    """Structures qui envoient le moins leurs rapports sur la période (au moins 3 mois attendus)."""
    lignes = (qs.values("niveau", "uid_source", "nom_structure", "district__nom", "commune")
              .annotate(**SOMMES).filter(attendu__gte=3))
    lignes = [_ligne(**{k: v for k, v in r.items() if k in SOMMES}, nom=r["nom_structure"], niveau=r["niveau"],
                     district=r["district__nom"], commune=r["commune"]) for r in lignes]
    lignes.sort(key=lambda l: (l["completude"], -l["attendu"]))
    return lignes[:limite]


# --- V2 : descente commune puis fokontany / formation sanitaire -------------------------------

def par_commune(qs, district):
    """Communes officielles du district (points de la carte) + une ligne pour les noms non reconnus."""
    lignes = {r["zone__pcode"]: r for r in qs.filter(district__pcode=district).exclude(zone=None)
              .values("zone__pcode").annotate(**SOMMES)}
    communes = ZoneAdmin.objects.filter(niveau=3, parent__pcode=district).order_by("nom")
    res = [_ligne(**{k: v for k, v in lignes.get(z.pcode, {}).items() if k in SOMMES},
                  pcode=z.pcode, nom=z.nom, x=z.x, y=z.y, vide=z.pcode not in lignes) for z in communes]
    inconnues = qs.filter(district__pcode=district, zone=None)
    noms = sorted(set(inconnues.values_list("commune", flat=True)))
    if noms:
        res.append(_ligne(**inconnues.aggregate(**SOMMES), pcode="", nom="Communes non reconnues",
                          x=None, y=None, vide=False, noms=noms))
    return res


def par_structure(qs):
    """Fokontany (communautaire) et formations sanitaires, triés de la plus faible complétude à la plus forte."""
    lignes = (qs.values("niveau", "uid_source", "nom_structure", "type_structure", "rattachement")
              .annotate(**SOMMES))
    res = [_ligne(**{k: v for k, v in r.items() if k in SOMMES}, nom=r["nom_structure"], niveau=r["niveau"],
                  type=r["type_structure"] or ("Fokontany" if r["niveau"] == "communautaire" else ""),
                  rattachement=r["rattachement"]) for r in lignes]
    res.sort(key=lambda l: (l["completude"] if l["completude"] is not None else 2, l["nom"]))
    return res


# --- Cahier des charges ch. 5 : « Clic District → Communes → Fokontany points GPS » -----------------

CARDINAUX = {"nord": "avaratra", "sud": "atsimo", "est": "atsinanana", "ouest": "andrefana", "centre": "afovoany"}


def _cle_fokontany(nom):
    from imports.lecteurs import cle_nom
    return " ".join(CARDINAUX.get(m, m) for m in cle_nom(nom).split())


def positionner_fokontany(structures, commune):
    """Ajoute à chaque fokontany de la liste sa position GPS (feuille mdg_admin4 / mdg_adminpoints).
    Rapprochement par le nom dans la commune : nom exact (sans accents ni ponctuation, Nord/Sud… traduits),
    sinon ressemblance d'au moins 90 % avec un seul fokontany de la commune. Sinon : pas de position."""
    import difflib
    officiels = {}
    for z in ZoneAdmin.objects.filter(niveau=4, parent__pcode=commune, x__isnull=False):
        officiels.setdefault(_cle_fokontany(z.nom), []).append(z)
    cles = list(officiels)
    for s in structures:
        s["x"] = s["y"] = None
        s["position"] = ""
        if s["niveau"] != "communautaire":
            continue
        c = _cle_fokontany(s["nom"])
        trouve = officiels.get(c)
        if trouve and len(trouve) == 1:
            s["position"] = "exacte"
        else:
            proches = difflib.get_close_matches(c, cles, n=2, cutoff=0.9)
            if len(proches) == 1 and len(officiels[proches[0]]) == 1:
                trouve, s["position"] = officiels[proches[0]], "approchée"
        if s["position"]:
            s["x"], s["y"], s["pcode_officiel"], s["nom_officiel"] = trouve[0].x, trouve[0].y, trouve[0].pcode, trouve[0].nom
    return structures
