"""Tableau de bord des activités : remplace les feuilles Dashboard, Statut et Forecast Cloture.

Décision du 10/12/2026 : on affiche toutes les valeurs à jour (comme Excel), avec le
nombre de saisies encore en attente de validation.
"""
import json
from collections import defaultdict
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from activites.models import Activite, Saisie
from referentiels.choix import EtatSaisie, StatutActivite
from referentiels.models import Entite, GroupeCout, Module, Responsable, TypeActivite

from .services import indicateurs, taux_physique_pondere

# Axe : (titre, fonction qui donne (clé de filtre, libellé) pour une activité, paramètre de filtre)
AXES = [
    # (clé, titre, valeur -> (filtre, libellé, clé de tri))
    ("module", "Module", lambda a: (str(a.intervention.module_id), a.intervention.module.libelle, a.intervention.module.libelle)),
    ("groupe", "Groupe de coût", lambda a: (a.element_cout.groupe.code, str(a.element_cout.groupe), a.element_cout.groupe.numero)),
    ("agmo", "AGMO", lambda a: (a.entite_agmo.sigle, a.entite_agmo.sigle, a.entite_agmo.sigle)),
    ("responsable", "Responsable UCP", lambda a: (a.responsable_pr.code, a.responsable_pr.code, a.responsable_pr.code)),
]


FILTRES = ("module", "groupe", "element", "agmo", "responsable", "region", "district", "periode", "couleur",
           "type", "statut")


def valeurs(params, cle):
    """Ch. 6 : chaque filtre accepte plusieurs valeurs, séparées par des virgules dans l'URL (?module=1,3)
    ou répétées (?module=1&module=3, formulaires Django)."""
    brut = params.getlist(cle) if hasattr(params, "getlist") else [params.get(cle) or ""]
    if isinstance(brut, str):
        brut = [brut]
    return [v.strip() for b in brut for v in str(b or "").split(",") if v.strip()]


def parametres_filtres(params):
    return {cle: ",".join(valeurs(params, cle)) for cle in FILTRES}


COULEURS = [("rouge", "Rouge (< 30 %)"), ("jaune", "Jaune (30–60 %)"), ("bleu", "Bleu (60–95 %)"), ("vert", "Vert (> 95 %)")]


def couleur_de(taux):
    """Couleur officielle d'un taux (cahier des charges, ch. 8), None sans taux."""
    if taux is None:
        return None
    return "rouge" if taux < Decimal("0.30") else "jaune" if taux < Decimal("0.60") else "bleu" if taux <= Decimal("0.95") else "vert"


def filtrer_couleur(activites, couleurs):
    """Ch. 6 : « Couleur = Rouge » garde les activités dont le taux de réalisation physique est rouge.
    Les activités sans résultat saisi n'ont pas de couleur : elles sortent dès qu'une couleur est choisie."""
    if isinstance(couleurs, str):
        couleurs = [c for c in couleurs.split(",") if c]
    return [a for a in activites if couleur_de(a.taux_physique()) in couleurs] if couleurs else list(activites)


def filtrer(qs, params):
    """Filtres combinables du tableau de bord, de la liste des activités et des exports (ch. 6).
    Plusieurs valeurs d'un même filtre = OU ; filtres différents = ET."""
    for cle, champ in (("module", "intervention__module_id"), ("groupe", "element_cout__groupe__code"),
                       ("element", "element_cout__code"), ("agmo", "entite_agmo__sigle"),
                       ("responsable", "responsable_pr__code"), ("type", "type__code"), ("statut", "statut")):
        v = valeurs(params, cle)
        if v:
            qs = qs.filter(**{f"{champ}__in": v})
    for cle in ("region", "district"):
        v = valeurs(params, cle)
        if v:
            qs = filtrer_region(qs, v)
    periodes = valeurs(params, "periode")
    if periodes:
        # Filtre financier : activités qui ont dépensé (comptabilité GC7) pendant ces périodes.
        qs = qs.filter(ligne_budgetaire__realisations__periode__code__in=periodes,
                       ligne_budgetaire__realisations__montant__gt=0).distinct()
    return qs


def filtrer_region(qs, regions):
    """Activités localisées dans ces zones (la zone elle-même ou une zone plus fine : les pcodes OCHA sont
    hiérarchiques). « national » : activités de niveau national ; « aucune » : non localisées."""
    from django.db.models import Q
    if isinstance(regions, str):
        regions = [r for r in regions.split(",") if r]
    q = Q(pk__in=[])
    for r in regions:
        q |= Q(zones__niveau=0) if r == "national" else Q(zones__isnull=True) if r == "aucune" else Q(zones__pcode__startswith=r)
    return qs.filter(q).distinct()


def carte_activites(activites, region=None):
    """Carte du tableau de bord (ch. 5) : par région, et par district de la région choisie, nombre d'activités,
    budget et taux moyen pondéré (formule du ch. 3) des activités qui y sont localisées.
    Une activité menée dans deux zones compte dans les deux."""
    from rma.models import ZoneAdmin

    def zones_vides(qs):
        return {z.pcode: {"nom": z.nom, "acts": []} for z in qs}

    regions = zones_vides(ZoneAdmin.objects.filter(niveau=1))
    districts = zones_vides(ZoneAdmin.objects.filter(niveau=2, parent__pcode=region)) if region else {}
    national = aucune = niveau_region = 0
    for a in activites:
        zones = list(a.zones.all())
        if not zones:
            aucune += 1
            continue
        if any(z.niveau == 0 for z in zones):
            national += 1
        for pc in {z.pcode[:4] for z in zones if z.niveau >= 1}:
            if pc in regions:
                regions[pc]["acts"].append(a)
        if region:
            dans = [z for z in zones if z.pcode.startswith(region)]
            if any(z.niveau == 1 for z in dans):
                niveau_region += 1
            for pc in {z.pcode[:7] for z in dans if z.niveau >= 2}:
                if pc in districts:
                    districts[pc]["acts"].append(a)

    def resume(d):
        acts = d.pop("acts")
        taux = taux_physique_pondere(acts)
        return {**d, "nb": len(acts), "budget": float(sum((a.budget_pluriannuel for a in acts), Decimal("0"))),
                "taux": float(taux) if taux is not None else None, "couleur": couleur_de(taux),
                "nb_physique": sum(1 for a in acts if a.taux_physique() is not None)}

    return {"regions": {pc: resume(d) for pc, d in regions.items()},
            "districts": {pc: resume(d) for pc, d in districts.items()},
            "region": region or "", "national": national, "non_localisees": aucune, "niveau_region": niveau_region}


def calculer(params):
    """Chiffres du tableau de bord (écran et export Excel) : (activités, total, tableaux par axe, filtres actifs)."""
    base = Activite.objects.filter(archivee=False).select_related(
        "intervention__module", "element_cout__groupe", "entite_agmo", "responsable_pr"
    )
    activites = filtrer_couleur(filtrer(base, params).prefetch_related("zones"), valeurs(params, "couleur"))
    total = indicateurs(activites)
    total["taux_pondere"] = taux_physique_pondere(activites)
    total["non_renseignes"] = sum(1 for a in activites if a.taux_physique() is None)
    total["nb_physique"] = len(activites) - total["non_renseignes"]
    from budget.services import totaux_par_activite
    gc7 = totaux_par_activite(activites)
    total["cumul_gc7"] = sum(gc7.values()) if gc7 else None
    total["ecart_gc7"] = (total["realisation_cumulee"] - total["cumul_gc7"]) if gc7 else None
    periodes = valeurs(params, "periode")
    if periodes:
        from django.db.models import Sum

        from budget.models import Realisation
        total["gc7_periode"] = Realisation.objects.filter(ligne__activite__in=activites, periode__code__in=periodes) \
            .aggregate(t=Sum("montant"))["t"] or Decimal("0")
        total["periodes"] = ", ".join(periodes)

    filtres_actifs = {k: v for k, v in params.items() if v}
    tableaux = []
    for cle, titre, fonction in AXES:
        groupes = defaultdict(list)
        libelles, tri = {}, {}
        for a in activites:
            valeur, libelle, ordre = fonction(a)
            groupes[valeur].append(a)
            libelles[valeur], tri[valeur] = libelle, ordre
        lignes = []
        for valeur in sorted(groupes, key=lambda v: tri[v]):
            ind = indicateurs(groupes[valeur])
            ind["taux_pondere"] = taux_physique_pondere(groupes[valeur])
            ind["nb_physique"] = sum(1 for a in groupes[valeur] if a.taux_physique() is not None)
            ind["controle_ok"] = sum(ind["par_statut"].values()) == ind["nombre_activites"]
            lignes.append({
                "valeur": valeur,
                "libelle": libelles[valeur],
                "ind": ind,
                "statuts": [ind["par_statut"].get(s, 0) for s, _ in StatutActivite.choices],
                "lien_liste": "/activites/?" + urlencode({**filtres_actifs, cle: valeur}),
                "lien_filtre": "?" + urlencode({**filtres_actifs, cle: valeur}),
            })
        tableaux.append({"cle": cle, "titre": titre, "lignes": lignes})

    return activites, total, tableaux, filtres_actifs


def choix_types():
    return [(t.code, f"{t.code} : {t.libelle}") for t in TypeActivite.objects.order_by("code")]


def choix_filtres():
    """Valeurs proposées dans les filtres du tableau de bord (écran Django et API React)."""
    return {
            "module": [(str(m.id), m.libelle) for m in Module.objects.order_by("libelle")],
            "groupe": [(g.code, str(g)) for g in GroupeCout.objects.order_by("numero")],
            "agmo": [(e.sigle, e.sigle) for e in Entite.objects.filter(activites_agmo__isnull=False).distinct().order_by("sigle")],
            "responsable": [(r.code, r.code) for r in Responsable.objects.filter(activites__isnull=False).distinct().order_by("code")],
            "region": choix_regions(),
            "element": choix_elements([]),
            "periode": choix_periodes(),
            "district": [],  # rempli selon la région choisie (choix_districts)
            "couleur": COULEURS,
            "type": choix_types(),
            "statut": StatutActivite.choices,
    }


def choix_districts(regions):
    """Ch. 6 : « District dépend de la Région choisie »."""
    from rma.models import ZoneAdmin
    if isinstance(regions, str):
        regions = [r for r in regions.split(",") if r]
    regions = [r for r in regions if len(r) == 4]
    if not regions:
        return []
    return [(z.pcode, z.nom if len(regions) == 1 else f"{z.nom} ({z.parent.nom})")
            for z in ZoneAdmin.objects.filter(niveau=2, parent__pcode__in=regions).select_related("parent").order_by("parent__nom", "nom")]


def choix_elements(groupes):
    """Ch. 6 : « Élément de coût, enfant de Groupe » : seulement les éléments des groupes choisis."""
    from referentiels.models import ElementCout
    qs = ElementCout.objects.filter(activites__isnull=False).distinct().order_by("code")
    if groupes:
        qs = qs.filter(groupe__code__in=groupes)
    return [(e.code, f"{e.code} {e.libelle}") for e in qs]


def choix_periodes():
    from budget.models import Periode
    return [(p.code, f"{p.code} — {p.libelle}" if p.libelle else p.code)
            for p in Periode.objects.order_by("date_debut") if p.code]


def choix_regions():
    from rma.models import ZoneAdmin
    return ([("national", "Niveau national"), ("aucune", "Non localisées")]
            + [(z.pcode, z.nom) for z in ZoneAdmin.objects.filter(niveau=1).order_by("nom")])


@login_required
def tableau_de_bord_react(request):
    """Écran React (frontend/src/pages/TableauDeBord.jsx), alimenté par /api/tableau-de-bord/."""
    from django.templatetags.static import static
    from django.urls import reverse
    return render(request, "react/page.html", {
        "titre": "Tableau de bord", "page": "tableau-de-bord",
        "donnees": {"export": reverse("export_tableau_de_bord"), "geo": static("geo/districts.geojson")},
        "secours": reverse("tableau_de_bord_classique"),
    })


@login_required
def taches_react(request):
    """Tableau de bord des tâches (frontend/src/pages/TableauTaches.jsx), alimenté par /api/taches/."""
    from django.urls import reverse
    return render(request, "react/page.html", {
        "titre": "Tableau de bord des tâches", "page": "tableau-taches",
        "donnees": {"export": reverse("export_taches")},
    })


@login_required
def tableau_de_bord(request):
    # Les utilisateurs internes voient le tableau de bord global (décision sur les rôles).
    params = parametres_filtres(request.GET)
    activites, total, tableaux, filtres_actifs = calculer(params)

    modules = tableaux[0]["lignes"]
    repartitions = {
        "statuts": {"libelles": [l for _, l in StatutActivite.choices],
                    "valeurs": [total["par_statut"].get(c, 0) for c, _ in StatutActivite.choices]},
        "modules": {"libelles": [m["libelle"] for m in modules],
                    "valeurs": [float(m["ind"]["budget_pluriannuel"] or 0) for m in modules]},
    }
    graphique = {
        "libelles": [m["libelle"] for m in modules],
        "absorption": [round(float(m["ind"]["taux_absorption"] or 0) * 100, 1) for m in modules],
        "cloture": [round(float(m["ind"]["taux_cloture"] or 0) * 100, 1) for m in modules],
    }

    return render(request, "tableaux_de_bord/tableau_de_bord.html", {
        "t": total,
        "tableaux": tableaux,
        "statuts": StatutActivite.choices,
        "graphique_json": json.dumps(graphique, ensure_ascii=False),
        "repartitions_json": json.dumps(repartitions, ensure_ascii=False),
        "en_attente": Saisie.objects.filter(etat=EtatSaisie.SOUMISE, activite__in=activites).count(),
        "params": params,
        "choix": {**choix_filtres(), "district": choix_districts(params["region"]),
                  "element": choix_elements(valeurs(params, "groupe"))},
        "filtres_actifs": bool(filtres_actifs),
    })
