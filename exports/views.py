"""Exports Excel : chaque export reprend exactement ce que l'écran affiche (mêmes filtres, même périmètre)."""
from datetime import date

from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.utils import timezone

from activites import services as act
from activites.models import Activite, Tache
from activites.views import filtrer_activites
from referentiels.choix import StatutActivite

from . import excel


# --- Mes activités (Suivi_Activités) ---------------------------------------------------------

@login_required
def activites(request):
    base = act.activites_visibles(request.user).select_related(
        "intervention__module", "element_cout__groupe", "entite_agmo", "entite_sr", "responsable_pr", "type",
    ).prefetch_related(Prefetch("taches", queryset=Tache.objects.select_related("etape").order_by("etape__ordre")), "zones")
    qs, (q, statut, delai, module) = filtrer_activites(request, base)
    qs = list(qs.order_by("code_tom2pro"))
    aujourd_hui = date.today()
    wb = excel.classeur()
    colonnes = [
        ("Code TOM²PRO", "texte", 11), ("Code activité", "texte", 10), ("Intitulé", "long", 55), ("Module", "texte", 30),
        ("Intervention", "texte", 30), ("Groupe de coût", "texte", 26), ("Élément de coût", "texte", 26), ("Type", "texte", 6),
        ("Responsable UCP", "texte", 14), ("Responsable SR", "texte", 14), ("AGMO", "texte", 14),
        ("Budget pluriannuel", "montant"), ("Réalisation cumulée", "montant"), ("Budget restant", "montant"),
        ("% Absorption", "taux"), ("Engagement", "montant"), ("Forecast clôture (restant − engagement)", "montant"), ("Réalisation prévisionnelle", "montant"),
        ("Indicateur de processus", "long", 35), ("Cible", "nombre"), ("Résultat réalisé", "nombre"),
        ("% Réalisation physique", "taux"), ("Contribution au module", "taux"), ("Statut", "texte", 13), ("Délai", "texte", 13), ("Tâches en retard", "entier"),
        ("Détails", "long", 40), ("Cause des écarts", "long", 40), ("Mesure d'atténuation", "long", 40),
        ("Localisation", "long", 30),
    ]
    from django.db.models import Sum
    budgets_modules = dict(Activite.objects.filter(archivee=False).values("intervention__module_id")
                           .annotate(s=Sum("budget_pluriannuel")).values_list("intervention__module_id", "s"))
    lignes = []
    for a in qs:
        retard = sum(1 for t in a.taches.all() if t.date_prevue and not t.date_realisation and t.date_prevue < aujourd_hui
                     and a.statut not in (StatutActivite.TERMINEE, StatutActivite.ABANDONNEE))
        lignes.append([
            a.code_tom2pro, a.code_activite, a.intitule, a.intervention.module.libelle, a.intervention.libelle,
            str(a.element_cout.groupe), str(a.element_cout), a.type.code, str(a.responsable_pr), str(a.entite_sr or ""),
            str(a.entite_agmo), a.budget_pluriannuel, a.realisation_cumulee, a.budget_restant(), a.taux_absorption(),
            a.engagement, a.forecast_effectif(), a.realisation_previsionnelle(), a.indicateur_processus, a.cible, a.resultat_realise,
            a.taux_physique(), a.contribution_module(budgets_modules.get(a.intervention.module_id, 0)), a.statut, a.delai, retard, a.details, a.cause_ecarts, a.mesure_attenuation,
            a.localisation,
        ])
    somme = lambda attr: sum((getattr(a, attr) for a in qs), 0)
    total = ["Total", "", f"{len(qs)} activités"] + [""] * 8 + [somme("budget_pluriannuel"), somme("realisation_cumulee"),
             sum((a.budget_restant() for a in qs), 0), None, somme("engagement"), sum((a.forecast_effectif() for a in qs), 0),
             sum((a.realisation_previsionnelle() for a in qs), 0)] + [""] * 11
    if qs and total[11]:
        total[14] = total[12] / total[11]
    entete = excel.contexte("Suivi des activités", request,
                            {"Recherche": q, "Statut": ", ".join(statut), "Délai": ", ".join(delai), "Module": ", ".join(module),
                             "Groupe": request.GET.get("groupe"), "AGMO": request.GET.get("agmo"),
                             "Responsable": request.GET.get("responsable"), "Région": request.GET.get("region"),
                             "Type d’activité": ", ".join(request.GET.getlist("type"))})
    excel.feuille(wb, "Suivi_Activités", colonnes, lignes, entete=entete, total=total)
    taches = []
    for a in qs:
        for t in a.taches.all():
            taches.append([a.code_tom2pro, t.code, t.etape.libelle, t.etape.get_statut_associe_display(),
                           t.date_prevue, t.date_realisation, t.retard_jours(aujourd_hui) or None, t.observation])
    excel.feuille(wb, "Tâches", [("Activité", "texte", 10), ("Étape", "texte", 7), ("Libellé de l'étape", "long", 45),
                                 ("Statut associé", "texte", 13), ("Date prévue", "date"), ("Date de réalisation", "date"),
                                 ("Jours de retard", "entier"), ("Observation", "long", 40)], taches)
    return excel.reponse(wb, "activites")


# --- Tableau de bord (Dashboard, Statut, Forecast Cloture) ---------------------------------------

@login_required
def tableau_de_bord(request):
    from tableaux_de_bord.views import calculer, choix_regions, parametres_filtres
    params = parametres_filtres(request.GET)
    _, t, tableaux, _ = calculer(params)
    wb = excel.classeur()
    entete = excel.contexte("Tableau de bord technico-financier", request,
                            {"Module": params["module"], "Groupe": params["groupe"], "AGMO": params["agmo"],
                             "Responsable": params["responsable"],
                             "Région": ", ".join(dict(choix_regions()).get(r, r) for r in params["region"].split(",") if r),
                             "District": params["district"], "Élément de coût": params["element"],
                             "Période": params["periode"], "Couleur": params["couleur"],
                             "Type d’activité": params["type"], "Statut": params["statut"]})
    synthese = [
        ("Budget pluriannuel", t["budget_pluriannuel"], "montant"), ("Réalisation cumulée", t["realisation_cumulee"], "montant"),
        ("% Absorption", t["taux_absorption"], "taux"), ("Budget restant", t["budget_restant"], "montant"),
        ("Nombre d'activités", t["nombre_activites"], "entier"), ("Terminées", t["terminees"], "entier"),
        ("Abandonnées", t["abandonnees"], "entier"), ("Clôturées (terminées + abandonnées)", t["cloturees"], "entier"),
        ("Restantes", t["restantes"], "entier"), ("% Clôture", t["taux_cloture"], "taux"),
        ("Performance (clôture × absorption)", t["performance"], "taux"),
        ("Réalisation prévisionnelle à la clôture", t["realisation_previsionnelle"], "montant"),
        ("% Absorption prévisionnelle", t["absorption_previsionnelle"], "taux"), ("Reliquat", t["reliquat"], "montant"),
        ("Réalisation physique pondérée", t["taux_pondere"], "taux"),
        ("Réalisation comptable GC7", t.get("cumul_gc7"), "montant"),
    ]
    ws = excel.feuille(wb, "Synthèse", [("Indicateur", "texte", 42), ("Valeur", "nombre", 18)],
                       [[l, v] for l, v, _ in synthese], entete=entete)
    for i, (_, _, type_) in enumerate(synthese):
        ws.cell(ws.max_row - len(synthese) + 1 + i, 2).number_format = excel.FORMATS[type_]
    colonnes = [("Budget", "montant"), ("Réalisation", "montant"), ("% Absorption", "taux"), ("Restant", "montant"),
                ("Activités", "entier"), ("Clôturées", "entier"), ("% Clôture", "taux"), ("Restantes", "entier"),
                ("Performance", "taux"), ("Réalisation physique pondérée", "taux"), ("Résultats saisis", "entier"),
                ("Réalisation prévisionnelle", "montant"), ("% Absorption prévisionnelle", "taux"),
                ("Reliquat", "montant")]
    cles = ["budget_pluriannuel", "realisation_cumulee", "taux_absorption", "budget_restant", "nombre_activites",
            "cloturees", "taux_cloture", "restantes", "performance", "taux_pondere", "nb_physique", "realisation_previsionnelle",
            "absorption_previsionnelle", "reliquat"]
    statuts = [l for _, l in StatutActivite.choices]
    for tab in tableaux:
        excel.feuille(wb, f"Par {tab['titre'].lower()}", [(tab["titre"], "texte", 40)] + colonnes,
                      [[l["libelle"]] + [l["ind"][c] for c in cles] for l in tab["lignes"]],
                      entete=[f"Technico-financier et forecast par {tab['titre'].lower()}"],
                      total=["Total"] + [t[c] for c in cles])
    for tab in tableaux:
        excel.feuille(wb, f"Statut par {tab['titre'].lower()}"[:31],
                      [(tab["titre"], "texte", 40)] + [(s, "entier") for s in statuts] + [("Total", "entier"), ("Contrôle", "texte", 10)],
                      [[l["libelle"]] + l["statuts"] + [l["ind"]["nombre_activites"], "OK" if l["ind"]["controle_ok"] else "Écart"]
                       for l in tab["lignes"]],
                      entete=[f"Statut des activités par {tab['titre'].lower()}"],
                      total=["Total"] + [t["par_statut"].get(c, 0) for c, _ in StatutActivite.choices] + [t["nombre_activites"], ""])
    return excel.reponse(wb, "tableau-de-bord")


# --- Tableau de bord des tâches -----------------------------------------------------------------

@login_required
def taches(request):
    from tableaux_de_bord.taches import CODES_ETATS, ETATS, calculer_taches
    from tableaux_de_bord.views import choix_regions, parametres_filtres
    params = parametres_filtres(request.GET)
    d = calculer_taches(params)
    t = d["total"]
    wb = excel.classeur()
    entete = excel.contexte("Tableau de bord des tâches", request,
                            {"Type d'activité": params["type"], "Module": params["module"], "Groupe": params["groupe"],
                             "Élément de coût": params["element"], "AGMO": params["agmo"],
                             "Responsable": params["responsable"],
                             "Région": ", ".join(dict(choix_regions()).get(r, r) for r in params["region"].split(",") if r),
                             "District": params["district"], "Période": params["periode"], "Couleur": params["couleur"],
                             "Statut": params["statut"]})
    libelles = {c: l for c, l, *_ in ETATS}
    synthese = [("Activités", t["nb_activites"], "entier"), ("Activités en retard", t["activites_en_retard"], "entier"),
                ("Tâches", t["taches"], "entier"), ("Tâches réalisées", t["realisees"], "entier"),
                ("% tâches réalisées", t["taux_realisees"], "taux"),
                ("% réalisées à temps (parmi celles qui avaient une date prévue)", t["taux_a_temps"], "taux")]
    synthese += [(f"Tâches : {libelles[c]}", t["par_etat"][c], "entier") for c in CODES_ETATS]
    ws = excel.feuille(wb, "Synthèse", [("Indicateur", "texte", 52), ("Valeur", "nombre", 14)],
                       [[l, v] for l, v, _ in synthese], entete=entete)
    for i, (_, _, type_) in enumerate(synthese):
        ws.cell(ws.max_row - len(synthese) + 1 + i, 2).number_format = excel.FORMATS[type_]
    excel.feuille(wb, "Tâches par type", [("Type d'activité", "texte", 40), ("Activités", "entier")]
                  + [(libelles[c], "entier") for c in CODES_ETATS],
                  [[f"{b['code']} : {b['libelle']}", b["nb_activites"]] + [b["etats"][c] for c in CODES_ETATS] for b in d["types"]],
                  entete=["Nombre de tâches par type d'activité et par état"],
                  total=["Total", t["nb_activites"]] + [t["par_etat"][c] for c in CODES_ETATS])
    statuts = d["statuts"]
    excel.feuille(wb, "Activités par type", [("Type d'activité", "texte", 40)] + [(s["libelle"], "entier") for s in statuts]
                  + [("Total", "entier")],
                  [[f"{b['code']} : {b['libelle']}"] + [b["statuts"].get(s["code"], 0) for s in statuts] + [b["nb_activites"]]
                   for b in d["types"]],
                  entete=["Nombre d'activités par type et par statut"],
                  total=["Total"] + [t["par_statut"].get(s["code"], 0) for s in statuts] + [t["nb_activites"]])
    # Détail : une ligne par tâche, comme Suivi_Tache.
    codes = [l["code"] for b in d["types"] for l in b["lignes"]]
    qs = Tache.objects.filter(activite__code_tom2pro__in=codes, activite__archivee=False).select_related(
        "activite__type", "etape").order_by("activite__type__code", "activite__code_tom2pro", "etape__ordre")
    from datetime import date as _date
    from tableaux_de_bord.taches import etat_tache
    auj = _date.today()
    lignes = []
    for tc in qs:
        e = etat_tache(tc, tc.activite.statut, auj)
        retard = tc.retard_jours(auj) if tc.date_prevue and (tc.date_realisation or e == "en_retard") else None
        lignes.append([tc.activite.code_tom2pro, tc.activite.type.code, f"T{tc.etape.ordre}", tc.etape.libelle,
                       tc.date_prevue, tc.date_realisation, libelles[e], retard if retard and retard > 0 else None,
                       tc.activite.statut])
    excel.feuille(wb, "Détail des tâches", [("Activité", "texte", 10), ("Type", "texte", 6), ("Tâche", "texte", 7),
                                            ("Étape", "long"), ("Date prévue", "date"), ("Date réalisée", "date"),
                                            ("État", "texte", 26), ("Retard (j)", "entier"), ("Statut activité", "texte", 14)],
                  lignes, entete=[f"Situation au {auj.strftime('%d/%m/%Y')}"])
    return excel.reponse(wb, "taches")


# --- Budget GC7 ----------------------------------------------------------------------------------

@login_required
def budget(request):
    from budget import services as bs
    from budget.views import _programme
    programme, _ = _programme(request)
    filtres = bs.filtres_gc7(request.GET)
    toutes_periodes = bs.periodes_du(programme) if programme else []
    periodes = bs.periodes_affichees(toutes_periodes, filtres)
    base = bs.filtrer_lignes_gc7(bs.lignes_visibles(request.user, programme), filtres)
    lignes_qs = list(bs.selection_lignes(base.order_by("code"), request.GET))
    colonnes = ([("Code", "texte", 8), ("Libellé", "long", 45), ("Activité e-M&E", "texte", 10), ("Budget réduit", "montant")]
                + [(f"Réalisations {p.code} — {p.libelle}", "montant") for p in periodes]
                + [("Cumul GC7", "montant"), ("Budget restant", "montant"), ("Réalisé e-M&E (Plan-Suivi)", "montant"),
                   ("Écart e-M&E − GC7", "montant"), ("À expliquer", "texte", 10), ("Montants corrigés à la main", "texte", 14),
                   ("Explication des écarts de période", "long", 40), ("Explication des écarts cumulés", "long", 40)])
    lignes = []
    for l in lignes_qs:
        ms = bs.montants(l, periodes)
        corriges = ", ".join(p.code for p, r in zip(periodes, ms) if r and r.source == "saisie")
        e = bs.ecart(l)
        lignes.append([l.code, l.libelle, l.activite.code_tom2pro if l.activite else "", l.budget_reduit]
                      + [r.montant if r else 0 for r in ms]
                      + [bs.cumul(l), l.restant(), l.activite.realisation_cumulee if l.activite else None, e,
                         "Oui" if bs.a_expliquer(l) else "", corriges, l.explication_ecart_periode, l.explication_ecart_cumul])
    s = bs.synthese(lignes_qs, toutes_periodes)
    total = (["Total", "", "", s["budget"]] + [m for p, m in s["par_periode"] if p in periodes]
             + [s["cumul_gc7"], s["restant"], s["cumul_eme"], s["ecart"], s["nb_a_expliquer"], "", "", ""])
    wb = excel.classeur()
    excel.feuille(wb, "CUMUL", colonnes, lignes, total=total,
                  entete=excel.contexte(f"Suivi budgétaire GC7 — {programme}", request, {
                      "Module": ", ".join(filtres["module"]), "Groupe de coût": ", ".join(filtres["groupe"]),
                      "Élément de coût": ", ".join(filtres["element"]),
                      "Périodes affichées (cumul toutes périodes)": ", ".join(filtres["periode"]),
                  }))
    return excel.reponse(wb, "budget-GC7")


# --- Recommandations -----------------------------------------------------------------------------

@login_required
def recommandations(request):
    from recommandations import services as rs
    qs = (rs.visibles(request.user).select_related("axe__evaluation", "lead")
          .prefetch_related("entites_liees", "responsables_lies", "suivis__auteur", "sous_actions__responsable",
                            "sous_actions__entite", "pieces__deposee_par", "pieces__sous_action")
          .order_by("axe__evaluation__titre", "numero"))
    aujourd_hui = date.today()
    filtres = rs.filtres_liste(request.GET)
    lignes, suivis, sous_actions, pieces = [], [], [], []
    for r, urgence, _ in rs.filtrer_liste(qs, filtres, aujourd_hui):
        for pj in r.pieces.all():
            pieces.append([r.numero, f"{r.numero}.{pj.sous_action.ordre}" if pj.sous_action else "", pj.nom_original,
                           pj.description, str(pj.deposee_par), timezone.localtime(pj.date), pj.taille_lisible])
        for sa in r.sous_actions.all():
            sous_actions.append([f"{r.numero}.{sa.ordre}", sa.libelle, sa.porteur, sa.date_prevue, sa.statut,
                                 sa.date_realisation, "Oui" if sa.en_retard(aujourd_hui) else ""])
        derniers = sorted(r.suivis.all(), key=lambda s: s.date)
        lignes.append([r.numero, r.axe.libelle, r.sous_theme, r.constat, r.recommandations, r.texte_responsables,
                       str(r.lead), r.echeance_texte, r.date_indicative, r.jours_restants(aujourd_hui),
                       urgence, r.statut, r.date_cloture,
                       derniers[-1].commentaire if derniers else "",
                       ", ".join(str(e) for e in r.entites_liees.all()), ", ".join(str(p) for p in r.responsables_lies.all())])
        for s in derniers:
            suivis.append([r.numero, timezone.localtime(s.date) if s.auteur_id else None,
                           str(s.auteur) if s.auteur_id else "Repris du fichier Excel", s.statut,
                           "Oui" if s.proposition_cloture else "", s.commentaire])
    wb = excel.classeur()
    excel.feuille(wb, "Tableau de suivi", [
        ("N°", "entier", 6), ("Axe", "texte", 26), ("Sous-thème", "texte", 30), ("Constat", "long", 45),
        ("Recommandations", "long", 55), ("Responsable(s)", "long", 25), ("Lead UCP", "texte", 9),
        ("Échéance (texte du rapport)", "texte", 22), ("Date indicative", "date"), ("Jours restants", "entier"),
        ("Urgence", "texte", 16), ("Statut", "texte", 12), ("Date de clôture", "date"), ("Dernier commentaire", "long", 45),
        ("Entités qui suivent", "texte", 20), ("Responsables qui suivent", "texte", 18)], lignes,
        entete=excel.contexte("Suivi des recommandations", request, {
            "Recherche": filtres["q"], "Axe": ", ".join(filtres["axe"]), "Lead": ", ".join(filtres["lead"]),
            "Responsables liés": ", ".join(filtres["responsable"]), "Statut": ", ".join(filtres["statut"]),
            "Urgence": ", ".join(filtres["urgence"]), "Clôture proposée": "Oui" if filtres["cloture"] else "",
        }))
    excel.feuille(wb, "Historique du suivi", [("N°", "entier", 6), ("Date", "date", 16), ("Auteur", "texte", 22),
                                              ("Nouveau statut", "texte", 13), ("Propose la clôture", "texte", 10),
                                              ("Commentaire", "long", 70)], suivis)
    excel.feuille(wb, "Sous-actions", [("N°", "texte", 8), ("Action à mener", "long", 60), ("Porteur", "texte", 24),
                                       ("Échéance", "date"), ("Avancement", "texte", 13), ("Réalisée le", "date"),
                                       ("En retard", "texte", 9)], sous_actions)
    excel.feuille(wb, "Pièces jointes", [("N°", "entier", 6), ("Sous-action", "texte", 10), ("Fichier", "texte", 40),
                                         ("Description", "long", 40), ("Déposée par", "texte", 18), ("Date", "date", 16),
                                         ("Taille", "texte", 9)], pieces)
    for row in wb["Pièces jointes"].iter_rows(min_row=2, min_col=6, max_col=6):
        for c in row:
            c.number_format = "DD/MM/YYYY HH:MM"
    ws = wb["Historique du suivi"]
    for row in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        for c in row:
            c.number_format = "DD/MM/YYYY HH:MM"
    return excel.reponse(wb, "recommandations")


# --- RMA ---------------------------------------------------------------------------------------

@login_required
def rma(request):
    from rma import services as ms
    periodes = ms.periodes_disponibles()
    p, _, _, _ = ms.selection(request.GET, periodes)
    qs = ms.filtrer(p)
    cols = [("Attendus", "entier"), ("Reçus", "entier"), ("À temps", "entier"), ("Complétude", "taux"), ("Promptitude", "taux")]
    val = lambda x: [x["attendu"], x["recu"], x["a_temps"], x["completude"], x["promptitude"]]
    t = ms.total(qs)
    entete = excel.contexte("Rapports mensuels d'activité (RMA)", request, {
        "Niveau": ms.NIVEAUX.get(p["niveau"], ""), "Type": p["type"], "De": ms.libelle_mois(p["debut"]),
        "À": ms.libelle_mois(p["fin"]), "Région": p["region"], "District": p["district"], "Commune": p["commune"]})
    wb = excel.classeur()
    if not p["region"]:
        excel.feuille(wb, "Par région", [("Région", "texte", 26), ("Code P", "texte", 8)] + cols,
                      [[r["nom"], r["pcode"]] + val(r) for r in ms.par_region(qs)], entete=entete, total=["Madagascar", ""] + val(t))
    excel.feuille(wb, "Par district", [("Région", "texte", 22), ("District", "texte", 26), ("Code P", "texte", 10)] + cols,
                  [[d["nom_region"], d["nom"], d["pcode"]] + val(d) for d in ms.par_district(qs, region=p["region"] or None)],
                  entete=entete, total=["Total", "", ""] + val(t))
    if p["district"]:
        excel.feuille(wb, "Par commune", [("Commune", "texte", 28), ("Code P", "texte", 12)] + cols,
                      [[c["nom"], c["pcode"]] + val(c) for c in ms.par_commune(ms.filtrer({**p, "commune": ""}), p["district"])
                       if not c["vide"]], entete=entete)
    if p["commune"]:
        excel.feuille(wb, "Par structure", [("Structure", "texte", 34), ("Type", "texte", 12), ("Rattachement", "texte", 26)] + cols,
                      [[x["nom"], x["type"], x["rattachement"]] + val(x) for x in ms.par_structure(qs)], entete=entete)
    excel.feuille(wb, "Par mois", [("Mois", "texte", 12), ("Période", "texte", 9)] + cols,
                  [[m["libelle"], m["periode"]] + val(m) for m in ms.par_mois(qs)], total=["Total", ""] + val(t))
    couverture = ms.couverture_communes(qs, p)
    excel.feuille(wb, "Couverture des communes", [("Communes officielles", "entier"),
                  ("Avec au moins un rapport reçu", "entier"), ("Couverture", "taux")],
                  [[couverture["communes"], couverture["couvertes"], couverture["taux"]]], entete=entete)
    excel.feuille(wb, "Structures en difficulté", [("Structure", "texte", 34), ("Niveau", "texte", 18), ("District", "texte", 22),
                                                   ("Commune", "texte", 22)] + cols,
                  [[s["nom"], "Formation sanitaire" if s["niveau"] == "csb" else "Fokontany", s["district"], s["commune"]] + val(s)
                   for s in ms.structures_en_difficulte(qs, limite=500)],
                  entete=["Structures qui envoient le moins leurs rapports (500 premières, au moins 3 rapports attendus)"])
    return excel.reponse(wb, "RMA")
