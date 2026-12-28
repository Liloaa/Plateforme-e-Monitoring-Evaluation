"""Service d'import (UC05) : contrôle, enregistrement « tout ou rien », rapport.

Version actuelle : types et étapes (Listes_Taches) et reprise initiale de
Plan-Suivi. La prévisualisation à l'écran viendra avec les vues : ici,
`simuler=True` fait tout le travail puis annule la transaction.
"""
import re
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


def importer_recommandations(chemin, programme=None, auteur=None, simuler=False):
    """Reprise du Tableau de suivi des recommandations (tout ou rien).

    Ré-importer le même fichier met à jour les recommandations (même numéro dans la même
    évaluation) sans dupliquer les commentaires. Les entités liées ne sont pas dans le
    fichier : l'administrateur les choisit ensuite (RG24)."""
    from recommandations.models import Axe, Evaluation, Recommandation, SuiviRecommandation
    from referentiels.choix import StatutRecommandation

    from .lecteurs import LecteurRecommandations

    lecteur = LecteurRecommandations(chemin)
    lignes, erreurs = lecteur.lire()
    statuts = dict(StatutRecommandation.choices)
    for d in lignes:
        if d["statut"] not in statuts:
            erreurs.append({"feuille": "Tableau de suivi", "ligne": d["ligne"],
                            "message": f"Statut « {d['statut']} » inconnu ({', '.join(statuts)})."})
    numeros = [d["numero"] for d in lignes]
    for n in {x for x in numeros if numeros.count(x) > 1}:
        erreurs.append({"feuille": "Tableau de suivi", "ligne": "-", "message": f"Numéro {n} en double."})
    programme = programme or Programme.objects.order_by("pk").first()
    if programme is None:
        raise ImportRefuse("Aucun programme : importez d'abord Plan-Suivi ou créez un programme.")
    rapport = {"evaluation": lecteur.titre(), "recommandations": 0, "creees": 0, "commentaires": 0,
               "leads_crees": [], "erreurs": erreurs}
    if erreurs:
        return rapport
    try:
        with transaction.atomic():
            ev, _ = Evaluation.objects.get_or_create(programme=programme, titre=lecteur.titre())
            for d in lignes:
                axe, _ = Axe.objects.get_or_create(evaluation=ev, libelle=d["axe"])
                lead, cree = Responsable.objects.get_or_create(code=d["lead"])
                if cree:
                    rapport["leads_crees"].append(lead.code)
                valeurs = {k: d[k] for k in ("sous_theme", "constat", "recommandations", "texte_responsables",
                                             "echeance_texte", "date_indicative", "statut")}
                valeurs.update(axe=axe, lead=lead)
                reco = Recommandation.objects.filter(axe__evaluation=ev, numero=d["numero"]).first()
                if reco:
                    for k, v in valeurs.items():
                        setattr(reco, k, v)
                else:
                    reco = Recommandation(numero=d["numero"], **valeurs)
                    rapport["creees"] += 1
                reco.save()
                if d["commentaire"] and not reco.suivis.filter(auteur=None, commentaire=d["commentaire"]).exists():
                    SuiviRecommandation.objects.create(recommandation=reco, auteur=None, commentaire=d["commentaire"])
                    rapport["commentaires"] += 1
                rapport["recommandations"] += 1
            if simuler:
                raise Simulation
            _enregistrer_rapport("recommandations", chemin, programme, auteur, len(lignes), rapport)
    except Simulation:
        rapport["simulation"] = True
    return rapport


def _rattacher(ligne_code, budget, programme, deja_pris):
    """Trouve l'activité d'une ligne GC7 : même code, sinon même numéro avec l'autre lettre et même budget
    (cas N225/N226 de GC7 = H225/H226 de Plan-Suivi). Renvoie (activite, note)."""
    a = Activite.objects.filter(programme=programme, code_tom2pro=ligne_code).first()
    if a:
        return a, ""
    autre = ("N" if ligne_code[0] == "H" else "H") + ligne_code[1:]
    a = Activite.objects.filter(programme=programme, code_tom2pro=autre).first()
    if a and autre not in deja_pris and abs(a.budget_pluriannuel - budget) <= Decimal("1"):
        return a, f"{ligne_code} (GC7) rattachée à {autre} : même numéro et même budget."
    return None, ""


def importer_gc7(chemin, programme=None, auteur=None, simuler=False, nom_fichier=None):
    """Import du Suivi budgétaire GC7 (feuille CUMUL), tout ou rien.

    - Crée les périodes nouvelles (A4…) à partir des en-têtes.
    - Remplace les montants des périodes présentes dans le fichier, y compris une correction
      manuelle (le rapport la signale) : la comptabilité TOM²PRO fait foi.
    - Ne touche pas à la réalisation cumulée de Plan-Suivi : e-M&E affiche les deux et l'écart.
    - Garde une explication saisie dans e-M&E si la cellule du fichier est vide.
    """
    from budget.models import LigneBudgetaire, Periode, Realisation

    from .lecteurs import LecteurGC7

    lecteur = LecteurGC7(chemin)
    lignes, total, erreurs, avertissements = lecteur.lire()
    programme = programme or Programme.objects.order_by("pk").first()
    if programme is None:
        raise ImportRefuse("Aucun programme : importez d'abord Plan-Suivi ou créez un programme.")
    for code, libelle, debut, fin in lecteur.periodes:
        if not (programme.date_debut <= debut and fin <= programme.date_fin):
            avertissements.append(f"La période {code} ({libelle}) déborde du programme {programme.code}.")
    rapport = {
        "fichier": nom_fichier or lecteur.nom, "periodes": [p[0] for p in lecteur.periodes], "periodes_creees": [],
        "lignes": len(lignes), "lignes_creees": 0, "montants_modifies": 0, "corrections_remplacees": [],
        "rattachements": [], "sans_activite": [], "activites_sans_ligne": [], "ecarts_budget": [],
        "total_budget": str(sum((d["budget"] for d in lignes), Decimal("0"))),
        "total_cumul": str(sum((d["cumul_fichier"] for d in lignes), Decimal("0"))),
        "erreurs": erreurs, "avertissements": avertissements,
    }
    if erreurs:
        return rapport
    try:
        with transaction.atomic():
            periodes = []
            for code, libelle, debut, fin in lecteur.periodes:
                p, cree = Periode.objects.get_or_create(
                    programme=programme, code=code, defaults={"libelle": libelle, "date_debut": debut, "date_fin": fin})
                if cree:
                    rapport["periodes_creees"].append(code)
                periodes.append(p)
            codes_fichier = {d["code"] for d in lignes}
            lignes_liees = set()
            for d in lignes:
                ligne, cree = LigneBudgetaire.objects.get_or_create(
                    programme=programme, code=d["code"], defaults={"libelle": d["libelle"]})
                rapport["lignes_creees"] += cree
                ligne.libelle = d["libelle"] or ligne.libelle
                ligne.budget_reduit = d["budget"]
                if d["expl_periode"]:
                    ligne.explication_ecart_periode = d["expl_periode"]
                if d["expl_cumul"]:
                    ligne.explication_ecart_cumul = d["expl_cumul"]
                if ligne.activite_id is None:
                    a, note = _rattacher(d["code"], d["budget"], programme, codes_fichier)
                    if a and LigneBudgetaire.objects.filter(activite=a).exclude(pk=ligne.pk).exists():
                        a = None
                    if a:
                        ligne.activite, ligne.note_rattachement = a, note
                        if note:
                            rapport["rattachements"].append(note)
                ligne.save()
                if ligne.activite_id:
                    lignes_liees.add(ligne.activite_id)
                    if abs(ligne.activite.budget_pluriannuel - d["budget"]) > Decimal("1"):
                        rapport["ecarts_budget"].append(
                            f"{d['code']} : budget GC7 {d['budget']} ≠ budget de l'activité {ligne.activite.budget_pluriannuel}")
                elif d["budget"] or any(d["montants"]):
                    rapport["sans_activite"].append(d["code"])
                for p, montant in zip(periodes, d["montants"]):
                    r, cree = Realisation.objects.get_or_create(ligne=ligne, periode=p, defaults={"montant": montant})
                    if cree:
                        continue
                    if r.montant != montant or r.source != Realisation.IMPORT:
                        if r.source == Realisation.SAISIE and r.montant != montant:
                            rapport["corrections_remplacees"].append(f"{d['code']} {p.code} : {r.montant} → {montant}")
                        r.montant, r.source, r.saisi_par = montant, Realisation.IMPORT, None
                        r.save()
                        rapport["montants_modifies"] += 1
            rapport["activites_sans_ligne"] = list(
                Activite.objects.filter(programme=programme, archivee=False).exclude(pk__in=lignes_liees)
                .values_list("code_tom2pro", flat=True))
            if simuler:
                raise Simulation
            _enregistrer_rapport("gc7", nom_fichier or chemin, programme, auteur, len(lignes), rapport)
    except Simulation:
        rapport["simulation"] = True
    return rapport


# --- Découpage administratif et RMA ----------------------------------------------------------

def importer_decoupage(chemin, auteur=None):
    """Pays, 24 régions, districts, communes et fokontany (codes P OCHA) avec leurs coordonnées. Ré-importable.
    Les 17 000 fokontany sont écrits par paquets (création et mise à jour groupées)."""
    from rma.models import ZoneAdmin

    from .lecteurs import LecteurDecoupage

    zones, points = LecteurDecoupage(chemin).lire()
    rapport = {"zones": {0: 0, 1: 0, 2: 0, 3: 0, 4: 0}, "sans_coordonnees": 0, "erreurs": []}
    with transaction.atomic():
        par_pcode = {}
        for z in sorted((z for z in zones if z["niveau"] <= 3), key=lambda z: z["niveau"]):
            if not z["pcode"]:
                continue
            x, y = points.get(z["pcode"], (None, None))
            obj, _ = ZoneAdmin.objects.update_or_create(pcode=z["pcode"], defaults={
                "niveau": z["niveau"], "nom": z["nom"], "parent": par_pcode.get(z["parent"]), "x": x, "y": y})
            par_pcode[z["pcode"]] = obj
            rapport["zones"][z["niveau"]] += 1
            rapport["sans_coordonnees"] += x is None and z["niveau"] <= 2
        # Fokontany (niveau 4)
        existants = {z.pcode: z for z in ZoneAdmin.objects.filter(niveau=4)}
        a_creer, a_maj = [], []
        for z in zones:
            if z["niveau"] != 4 or not z["pcode"]:
                continue
            x, y = points.get(z["pcode"], (None, None))
            parent = par_pcode.get(z["parent"])
            obj = existants.get(z["pcode"])
            if obj:
                obj.nom, obj.parent, obj.x, obj.y = z["nom"], parent, x, y
                a_maj.append(obj)
            else:
                a_creer.append(ZoneAdmin(pcode=z["pcode"], niveau=4, nom=z["nom"], parent=parent, x=x, y=y))
            rapport["zones"][4] += 1
        ZoneAdmin.objects.bulk_create(a_creer, batch_size=2000)
        ZoneAdmin.objects.bulk_update(a_maj, ["nom", "parent", "x", "y"], batch_size=2000)
        rapport["fokontany_sans_coordonnees"] = sum(1 for o in a_creer + a_maj if o.x is None)
        _enregistrer_rapport("admin", chemin, None, auteur, sum(rapport["zones"].values()), rapport)
    return rapport


class ResolveurLieux:
    """Retrouve le district et la commune officiels d'une ligne RMA.
    Ordre : nom exact (sans accents) -> alias saisi par l'admin -> la commune est un district
    (Antananarivo Renivohitra : les 6 arrondissements sont des districts dans le découpage)."""

    def __init__(self):
        from rma.models import AliasLieu, ZoneAdmin
        from .lecteurs import cle_nom
        self.cle = cle_nom
        self.districts = {cle_nom(z.nom): z for z in ZoneAdmin.objects.filter(niveau=2)}
        self.communes = {(z.parent_id, cle_nom(z.nom)): z for z in ZoneAdmin.objects.filter(niveau=3)}
        self.alias_d = {cle_nom(a.nom_source): a.zone for a in AliasLieu.objects.filter(niveau=2).select_related("zone")}
        self.alias_c = {(a.district_id, cle_nom(a.nom_source)): a.zone
                        for a in AliasLieu.objects.filter(niveau=3).select_related("zone")}
        self._cache = {}

    def resoudre(self, district, commune):
        cle = (district, commune)
        if cle not in self._cache:
            d = self.districts.get(self.cle(district)) or self.alias_d.get(self.cle(district))
            if d is None:
                d = self.districts.get(self.cle(commune))  # commune = arrondissement-district
            c = None
            if d is not None:
                c = self.communes.get((d.pk, self.cle(commune))) or self.alias_c.get((d.pk, self.cle(commune)))
            self._cache[cle] = (d, c)
        return self._cache[cle]


def importer_rma(chemin, auteur=None, simuler=False):
    """Import RMA (tout ou rien). Les périodes présentes dans le fichier remplacent entièrement
    celles déjà en base (même niveau) : on peut réimporter un mois corrigé dans DHIS2."""
    from collections import Counter

    from rma.models import RapportRMA, ZoneAdmin

    from .lecteurs import LecteurRMA

    if not ZoneAdmin.objects.filter(niveau=2).exists():
        raise ImportRefuse("Importez d'abord le découpage administratif (importer_decoupage).")
    lecteur = LecteurRMA(chemin)
    lieux = ResolveurLieux()
    objets, erreurs = [], []
    inconnus, incoherences, vus = Counter(), Counter(), set()
    periodes, communes_inconnues = {}, Counter()
    par_niveau = Counter()
    for niveau, n, d in lecteur.lignes():
        if not re.fullmatch(r"20\d{2}(0[1-9]|1[0-2])", d["periode"]):
            erreurs.append({"feuille": lecteur.FEUILLES[niveau], "ligne": n, "message": f"Période « {d['periode']} » invalide (AAAAMM)."})
            continue
        if None in (d["attendu"], d["recu"], d["a_temps"]):
            incoherences[(lecteur.FEUILLES[niveau], n, d["nom"], d["periode"], f"texte au lieu d'un nombre : {d['brut']}")] += 1
            continue
        if not (0 <= d["a_temps"] <= d["recu"] <= d["attendu"]):
            incoherences[(lecteur.FEUILLES[niveau], n, d["nom"], d["periode"],
                          f"attendu / reçu / à temps = {d['brut']}")] += 1
            continue
        cle = (niveau, d["uid"], d["periode"])
        if cle in vus:
            erreurs.append({"feuille": lecteur.FEUILLES[niveau], "ligne": n,
                            "message": f"{d['nom']} ({d['uid']}) apparaît deux fois pour {d['periode']}."})
            continue
        vus.add(cle)
        district, commune = lieux.resoudre(d["district"], d["commune"])
        if district is None:
            inconnus[d["district"]] += 1
            continue
        if commune is None:
            communes_inconnues[(district.nom, d["commune"])] += 1
        periodes.setdefault(niveau, set()).add(d["periode"])
        par_niveau[niveau] += 1
        objets.append(RapportRMA(
            niveau=niveau, uid_source=d["uid"][:20], nom_structure=d["nom"][:150], type_structure=d["type"][:10],
            periode=d["periode"], district=district, zone=commune, commune=d["commune"][:150],
            rattachement=d["rattachement"][:150], attendu=d["attendu"], recu=d["recu"], a_temps=d["a_temps"]))
    for nom, nb in inconnus.most_common():
        erreurs.append({"feuille": "-", "ligne": "-", "message": f"District « {nom} » inconnu ({nb} lignes) : "
                        "ajoutez un alias (Paramétrage › Alias de lieux) ou corrigez le fichier."})
    rapport = {
        "fichier": lecteur.nom, "lignes": {k: v for k, v in par_niveau.items()},
        "periodes": {k: sorted(v) for k, v in periodes.items()},
        "communes_non_reconnues": len(communes_inconnues),
        "exemples_communes": [f"{d} › {c} ({n})" for (d, c), n in communes_inconnues.most_common(15)],
        "lignes_incoherentes": sum(incoherences.values()),
        "lignes_ignorees": [f"{f} ligne {n} : {nom} ({p}) — {motif}" for (f, n, nom, p, motif) in list(incoherences)[:50]],
        "erreurs": erreurs[:200],
    }
    if incoherences:
        rapport["avertissement"] = (f"{sum(incoherences.values())} ligne(s) ignorée(s) : valeur non numérique, "
                                    "ou reçu > attendu, ou à temps > reçu. À corriger dans DHIS2.")
    if erreurs:
        return rapport
    try:
        with transaction.atomic():
            for niveau, ps in periodes.items():
                rapport.setdefault("remplaces", {})[niveau] = RapportRMA.objects.filter(
                    niveau=niveau, periode__in=ps).delete()[0]
            RapportRMA.objects.bulk_create(objets, batch_size=5000)
            if simuler:
                raise Simulation
            _enregistrer_rapport("rma", chemin, None, auteur, len(objets), rapport)
    except Simulation:
        rapport["simulation"] = True
    return rapport
