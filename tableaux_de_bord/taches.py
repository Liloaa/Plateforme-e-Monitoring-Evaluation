"""Tableau de bord des tâches (cahier des charges, ch. 10) : KPIs, barres empilées par type d'activité et
« Gantt T1–T10 » (grille : une ligne par activité, une colonne par étape du type, couleur = état de la tâche).

Mêmes filtres que le tableau de bord des activités (ch. 6), plus le type d'activité.
Une tâche est « en retard » avec la même règle que le délai des activités (RG3) et le Gantt de la fiche :
date prévue dépassée, pas de date de réalisation, activité ni terminée ni abandonnée.
"""
from collections import Counter, OrderedDict
from datetime import date, timedelta

from activites.models import Activite, Tache
from referentiels.choix import Delai, StatutActivite
from referentiels.models import TypeActivite

ALERTE_JOURS = 30  # ch. 7 : l'alerte commence 30 jours avant la date prévue

# (code, libellé, couleur de fond, couleur du texte, symbole). Les symboles évitent que la couleur seule porte le sens.
ETATS = [
    ("a_temps", "Réalisée à temps", "#00B050", "#ffffff", "✓"),
    ("realisee_retard", "Réalisée en retard", "#0070C0", "#ffffff", "✓"),
    ("realisee", "Réalisée (sans date prévue)", "#8fd19e", "#0b3d1a", "✓"),
    ("en_retard", "En retard", "#FF0000", "#ffffff", "!"),
    ("bientot", f"Échéance ≤ {ALERTE_JOURS} j", "#FFC000", "#3d2e00", "⏰"),
    ("a_venir", "À venir", "#cfe2ff", "#052c65", "·"),
    ("non_planifiee", "Sans date prévue", "#e9ecef", "#6c757d", ""),
    ("sans_objet", "Sans objet (activité close)", "#ffffff", "#adb5bd", "—"),
]
CODES_ETATS = [e[0] for e in ETATS]
CLOSES = (StatutActivite.TERMINEE, StatutActivite.ABANDONNEE)


def etat_tache(tache, statut_activite, aujourd_hui):
    p, r = tache.date_prevue, tache.date_realisation
    if r:
        if not p:
            return "realisee"
        return "realisee_retard" if r > p else "a_temps"
    if statut_activite in CLOSES:
        return "sans_objet"
    if not p:
        return "non_planifiee"
    if p < aujourd_hui:
        return "en_retard"
    return "bientot" if p <= aujourd_hui + timedelta(days=ALERTE_JOURS) else "a_venir"


def _fr(d):
    return d.strftime("%d/%m/%Y") if d else "—"


def filtrer_types(qs, types):
    return qs.filter(type__code__in=types) if types else qs


def calculer_taches(params, visibles=None, aujourd_hui=None):
    """params : filtres du tableau de bord (+ « type »). visibles : codes des activités dont l'utilisateur peut
    ouvrir la fiche (lien), None = toutes."""
    from .views import filtrer, filtrer_couleur, valeurs

    aujourd_hui = aujourd_hui or date.today()
    base = Activite.objects.filter(archivee=False).select_related("type")
    activites = filtrer_couleur(filtrer_types(filtrer(base, params), valeurs(params, "type")).prefetch_related("zones"),
                                valeurs(params, "couleur"))
    activites = sorted(activites, key=lambda a: (a.type.code, a.code_tom2pro))
    ids = [a.pk for a in activites]
    taches = {}
    for t in Tache.objects.filter(activite_id__in=ids).select_related("etape").order_by("etape__ordre"):
        taches.setdefault(t.activite_id, []).append(t)

    types = OrderedDict((t.code, t) for t in TypeActivite.objects.prefetch_related("etapes").order_by("code"))
    par_type = OrderedDict((c, {"code": c, "libelle": t.libelle, "etats": Counter(), "statuts": Counter(),
                                "nb_activites": 0, "etapes": [], "lignes": []}) for c, t in types.items())
    for c, t in types.items():
        par_type[c]["etapes"] = [{"ordre": e.ordre, "code": f"T{e.ordre}", "libelle": e.libelle,
                                  "statut": e.statut_associe} for e in t.etapes.order_by("ordre")]

    total = Counter()
    statuts = Counter()
    retards_activites = 0
    prochaines = []
    for a in activites:
        bloc = par_type[a.type.code]
        bloc["nb_activites"] += 1
        bloc["statuts"][a.statut] += 1
        statuts[a.statut] += 1
        if a.delai == Delai.EN_RETARD:
            retards_activites += 1
        cellules = {}
        for t in taches.get(a.pk, []):
            e = etat_tache(t, a.statut, aujourd_hui)
            bloc["etats"][e] += 1
            total[e] += 1
            d = t.date_realisation or t.date_prevue
            retard = t.retard_jours(aujourd_hui) if t.date_prevue and (t.date_realisation or e == "en_retard") else None
            cellules[t.etape.ordre] = {
                "etat": e, "date": d.strftime("%d/%m/%y") if d else "",
                "bulle": (f"T{t.etape.ordre} {t.etape.libelle} — prévue : {_fr(t.date_prevue)} ; réalisée : "
                          f"{_fr(t.date_realisation)}" + (f" ; {retard} j de retard" if retard and retard > 0 else "")),
            }
            if e in ("en_retard", "bientot"):
                prochaines.append({"activite": a.code_tom2pro, "tache": f"T{t.etape.ordre}", "libelle": t.etape.libelle,
                                   "date_prevue": t.date_prevue.isoformat(), "jours": (t.date_prevue - aujourd_hui).days,
                                   "etat": e, "lien": visibles is None or a.code_tom2pro in visibles})
        bloc["lignes"].append({
            "code": a.code_tom2pro, "intitule": a.intitule, "statut": a.statut, "delai": a.delai,
            "lien": visibles is None or a.code_tom2pro in visibles,
            "cellules": [cellules.get(e["ordre"]) for e in bloc["etapes"]],
        })

    nb = sum(total.values())
    realisees = total["a_temps"] + total["realisee_retard"] + total["realisee"]
    datees = total["a_temps"] + total["realisee_retard"]
    prochaines.sort(key=lambda p: p["jours"])
    return {
        "etats": [{"code": c, "libelle": l, "fond": f, "texte": t, "symbole": s} for c, l, f, t, s in ETATS],
        "statuts": [{"code": c, "libelle": l} for c, l in StatutActivite.choices],
        "total": {
            "nb_activites": len(activites), "activites_en_retard": retards_activites,
            "par_statut": dict(statuts), "taches": nb, "realisees": realisees,
            "taux_realisees": realisees / nb if nb else None,
            "taux_a_temps": total["a_temps"] / datees if datees else None,
            "par_etat": {c: total[c] for c in CODES_ETATS},
            "planifiees": nb - total["non_planifiee"] - total["realisee"] - total["sans_objet"],
        },
        "types": [{**b, "etats": {c: b["etats"][c] for c in CODES_ETATS}, "statuts": dict(b["statuts"])}
                  for b in par_type.values() if b["nb_activites"]],
        "echeances": prochaines[:50],
        "aujourd_hui": aujourd_hui.isoformat(),
    }
