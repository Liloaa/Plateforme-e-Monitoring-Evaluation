"""API REST pour les écrans React. Session Django : mêmes droits et même double authentification que le site.

Chaque point d'accès réutilise les calculs des écrans Django : les chiffres sont identiques partout.
"""
from rest_framework.decorators import api_view
from rest_framework.response import Response

from activites.models import Saisie
from activites.services import est_admin
from referentiels.choix import EtatSaisie, StatutActivite


def _ind(ind):
    """Indicateurs d'un groupe d'activités, prêts pour le JSON (Decimal -> nombre)."""
    return {k: (float(v) if v is not None and not isinstance(v, (int, dict, str, bool)) else v) for k, v in ind.items()}


@api_view(["GET"])
def moi(request):
    u = request.user
    return Response({"identifiant": u.username, "nom": u.get_full_name() or u.username, "roles": u.roles,
                     "admin": est_admin(u)})


@api_view(["GET"])
def tableau_de_bord(request):
    from tableaux_de_bord.views import (calculer, carte_activites, choix_districts, choix_elements,
                                        choix_filtres, parametres_filtres, valeurs)
    params = parametres_filtres(request.query_params)
    regions = [r for r in valeurs(params, "region") if len(r) == 4]
    # Un district hors des régions choisies est ignoré ; un élément de coût hors des groupes choisis aussi.
    params["district"] = ",".join(d for d in valeurs(params, "district") if any(d.startswith(r) for r in regions))
    elements_ok = {c for c, _ in choix_elements(valeurs(params, "groupe"))}
    params["element"] = ",".join(e for e in valeurs(params, "element") if e in elements_ok)
    activites, total, tableaux, _ = calculer(params)
    choix = choix_filtres()
    choix["district"] = choix_districts(regions)
    choix["element"] = choix_elements(valeurs(params, "groupe"))
    return Response({
        "filtres": params,
        "choix": {k: [{"valeur": v, "libelle": l} for v, l in liste] for k, liste in choix.items()},
        "en_attente": Saisie.objects.filter(etat=EtatSaisie.SOUMISE, activite__in=activites).count(),
        "objectif_absorption": _objectif_absorption(None),
        "statuts": [{"code": c, "libelle": l} for c, l in StatutActivite.choices],
        "total": _ind(total),
        "axes": [{"cle": t["cle"], "titre": t["titre"],
                  "lignes": [{"valeur": l["valeur"], "libelle": l["libelle"], "statuts": l["statuts"],
                              "controle_ok": l["ind"]["controle_ok"], "ind": _ind(l["ind"])} for l in t["lignes"]]}
                 for t in tableaux],
        "carte": carte_activites(activites, regions[0] if len(regions) == 1 and len(valeurs(params, "region")) == 1 else None),
    })


def _objectif_absorption(programme):
    """Q7 : objectif d'absorption (Paramétrage, 80 % par défaut), en fraction."""
    from referentiels.models import Parametre, Programme
    programme = programme or Programme.objects.order_by("pk").first()
    if programme is None:
        return None
    try:
        return float(Parametre.lire(programme, Parametre.OBJECTIF_ABSORPTION)) / 100
    except ValueError:
        return 0.8


@api_view(["GET"])
def budget(request):
    """Tableau de bord Budget GC7 : mêmes calculs que l'écran /budget/ (budget/services.py)."""
    from budget import services
    from referentiels.models import Programme

    programmes = Programme.objects.order_by("code")
    pk = request.query_params.get("programme")
    programme = (programmes.filter(pk=pk).first() if pk and pk.isdigit() else None) or programmes.first()
    if programme is None:
        return Response({"programme": None, "programmes": []})
    periodes = services.periodes_du(programme)
    filtres = services.filtres_gc7(request.query_params)
    affichees = services.periodes_affichees(periodes, filtres)
    base = services.lignes_visibles(request.user, programme)
    champs = {
        "module": ("activite__intervention__module_id", "activite__intervention__module__libelle"),
        "groupe": ("activite__element_cout__groupe__code", "activite__element_cout__groupe__libelle"),
        "element": ("activite__element_cout__code", "activite__element_cout__libelle"),
    }
    reliees = base.filter(activite__isnull=False)
    choix = {cle: [{"valeur": str(v), "libelle": l} for v, l in reliees.values_list(id_, libelle).distinct().order_by(libelle)]
             for cle, (id_, libelle) in champs.items()}
    choix["periode"] = [{"valeur": p.code, "libelle": f"{p.code} — {p.libelle}".rstrip(" —")} for p in periodes]
    lignes = list(services.filtrer_lignes_gc7(base, filtres).select_related("activite__element_cout__groupe"))
    s = services.synthese(lignes, periodes)
    f = lambda v: None if v is None else float(v)

    groupes = {}
    for l in lignes:
        g = l.activite.element_cout.groupe if l.activite_id else None
        cle = g.code if g else ""
        e = groupes.setdefault(cle, {"code": cle, "numero": g.numero if g else 99,
                                     "libelle": f"{g.numero}. {g.libelle}" if g else "Lignes sans activité reliée",
                                     "budget": 0.0, "gc7": 0.0, "lignes": 0})
        e["budget"] += float(l.budget_reduit)
        e["gc7"] += float(services.cumul(l))
        e["lignes"] += 1
    groupes = sorted((g for g in groupes.values() if g["budget"] or g["gc7"]), key=lambda g: g["numero"])
    for g in groupes:
        g["budget"], g["gc7"] = round(g["budget"], 2), round(g["gc7"], 2)

    def resume(l):
        return {"id": l.pk, "code": l.code, "libelle": l.libelle,
                "activite": l.activite.code_tom2pro if l.activite_id else None,
                "budget": f(l.budget_reduit), "gc7": f(services.cumul(l))}

    top = sorted((l for l in lignes if services.cumul(l)), key=lambda l: services.cumul(l), reverse=True)[:10]
    ecarts = []
    for l in lignes:
        e = services.ecart(l)
        if e is not None and abs(e) > services.SEUIL_ECART:
            ecarts.append({**resume(l), "eme": f(l.activite.realisation_cumulee), "ecart": f(e),
                           "explication": l.explication_ecart_cumul})
    ecarts.sort(key=lambda x: abs(x["ecart"]), reverse=True)

    return Response({
        "objectif_absorption": _objectif_absorption(programme),
        "programme": {"valeur": programme.pk, "libelle": str(programme)},
        "programmes": [{"valeur": p.pk, "libelle": str(p)} for p in programmes],
        "choix": choix,
        "seuil": float(services.SEUIL_ECART),
        "admin": est_admin(request.user),
        "periodes": [{"code": p.code, "libelle": p.libelle, "debut": p.date_debut, "fin": p.date_fin,
                      "montant": f(m)} for p, m in s["par_periode"] if p in affichees],
        "synthese": {"budget": f(s["budget"]), "cumul_gc7": f(s["cumul_gc7"]), "restant": f(s["restant"]),
                     "absorption_gc7": f(s["absorption_gc7"]), "cumul_eme": f(s["cumul_eme"]),
                     "ecart": f(s["ecart"]), "nb_ecarts": s["nb_ecarts"], "nb_a_expliquer": s["nb_a_expliquer"],
                     "nb_corrections": s["nb_corrections"], "nb_lignes": len(lignes),
                     "nb_utiles": sum(1 for l in lignes if services.ligne_utile(l))},
        "groupes": groupes,
        "top": [resume(l) for l in top],
        "ecarts": ecarts,
    })


@api_view(["GET"])
def taches(request):
    """Tableau de bord des tâches (ch. 10), avec les filtres du tableau de bord des activités."""
    from activites.services import activites_visibles
    from tableaux_de_bord.taches import calculer_taches
    from tableaux_de_bord.views import choix_districts, choix_elements, choix_filtres, parametres_filtres, valeurs

    params = parametres_filtres(request.query_params)
    regions = [r for r in valeurs(params, "region") if len(r) == 4]
    params["district"] = ",".join(d for d in valeurs(params, "district") if any(d.startswith(r) for r in regions))
    elements_ok = {c for c, _ in choix_elements(valeurs(params, "groupe"))}
    params["element"] = ",".join(e for e in valeurs(params, "element") if e in elements_ok)
    visibles = set(activites_visibles(request.user).values_list("code_tom2pro", flat=True))
    donnees = calculer_taches(params, visibles)
    choix = choix_filtres()
    choix["district"] = choix_districts(regions)
    choix["element"] = choix_elements(valeurs(params, "groupe"))
    donnees["filtres"] = params
    donnees["choix"] = {k: [{"valeur": v, "libelle": l} for v, l in liste] for k, liste in choix.items()}
    total = donnees["total"]
    for k in ("taux_realisees", "taux_a_temps"):
        total[k] = float(total[k]) if total[k] is not None else None
    return Response(donnees)
