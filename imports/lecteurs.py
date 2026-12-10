"""Lecteurs de fichiers Excel (interface « Lecteur » du diagramme de services).

Un lecteur ne touche pas à la base : il lit le fichier, vérifie son format,
nettoie les valeurs et renvoie des dictionnaires. L'enregistrement est fait
par imports/services.py.
"""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import openpyxl


class FormatInvalide(Exception):
    """E1 de UC05 : mauvais fichier ou format inattendu."""


def texte(v):
    if v is None:
        return ""
    return re.sub(r"\s+", " ", str(v)).strip()


def decimal_ou_none(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        return Decimal(str(v)).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"Valeur non numérique : {v!r}")


def date_ou_none(v):
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    raise ValueError(f"Date invalide : {v!r}")


class Lecteur:
    feuilles_attendues = ()

    def __init__(self, chemin):
        self.chemin = chemin
        # data_only=True : on lit les valeurs calculées des formules (RG10).
        self.classeur = openpyxl.load_workbook(chemin, data_only=True, read_only=True)
        self.verifier_format()

    def verifier_format(self):
        manquantes = [f for f in self.feuilles_attendues if f not in self.classeur.sheetnames]
        if manquantes:
            raise FormatInvalide(f"Feuille(s) manquante(s) : {', '.join(manquantes)}")

    def lignes(self, feuille, ligne_entete=1, colonnes_attendues=()):
        ws = self.classeur[feuille]
        it = ws.iter_rows(min_row=ligne_entete, values_only=True)
        entete = [texte(c) for c in next(it)]
        manquantes = [c for c in colonnes_attendues if c not in entete]
        if manquantes:
            raise FormatInvalide(f"{feuille} : colonne(s) manquante(s) : {', '.join(manquantes)}")
        for num, valeurs in enumerate(it, start=ligne_entete + 1):
            if all(v is None for v in valeurs):
                continue
            yield num, dict(zip(entete, valeurs))


class LecteurListesTaches(Lecteur):
    """Feuille Listes_Taches : 5 types, chacun avec ses étapes et leur statut."""
    feuilles_attendues = ("Listes_Taches",)
    MOTIF_TYPE = re.compile(r"^([A-Z])\s*:\s*(.+)$")
    MOTIF_ETAPE = re.compile(r"^([A-Z])(\d+)\s*:\s*(.+)$")

    def lire(self):
        ws = self.classeur["Listes_Taches"]
        grille = [list(r) for r in ws.iter_rows(values_only=True)]
        types = []
        for col in range(0, len(grille[0]), 2):
            m = self.MOTIF_TYPE.match(texte(grille[0][col]))
            if not m:
                continue
            code, libelle = m.groups()
            etapes = []
            for ligne in grille[1:]:
                lib, statut = texte(ligne[col]), texte(ligne[col + 1])
                if not lib:
                    continue
                me = self.MOTIF_ETAPE.match(lib)
                if not me or me.group(1) != code:
                    raise FormatInvalide(f"Étape mal formée : {lib!r}")
                etapes.append({"ordre": int(me.group(2)), "libelle": me.group(3), "statut": statut})
            types.append({"code": code, "libelle": libelle, "etapes": etapes})
        return types


class LecteurPlanSuivi(Lecteur):
    """Reprise initiale : feuilles Suivi_Activités et Suivi_Tâches."""
    feuilles_attendues = ("Suivi_Activités", "Suivi_Tâches")
    COLONNES_ACTIVITES = (
        "Code TOM2PRO", "Code Activité", "Intitulé Activité", "Module", "Intervention",
        "Element Coût", "Groupe Coût", "Type Activité", "Responsable PR (UCP)", "Responsable SR",
        "AGMO", "Budget Pluriannuel", "Réalisation Cumulée", "Budget Restant", "Forecast clôture",
        "Indicateur Processus", "Valeur Prévisionnelle Indicateur", "Résultats Réalisation Indicateur",
        "Détails (Nombre, dates, lieu)", "Cause Écarts", "Mesure Atténuation",
    )
    COLONNES_TACHES = (
        "Code Activité", "Tâche Clé", "Date Prévisionnelle (à saisir)",
        "Date Réalisation (à saisir)", "Observation / Écart",
    )
    MOTIF_CODE = re.compile(r"^[HN]\d{3}$")          # RG22
    MOTIF_GROUPE = re.compile(r"^(\d+)\.\s*(.+?)\s*\(([A-Z]+)\)$")
    MOTIF_ELEMENT = re.compile(r"^(\d+\.\d+)\s+(.+)$")
    MOTIF_TACHE = re.compile(r"^([A-Z])(\d+)\s*:")

    def __init__(self, chemin):
        super().__init__(chemin)
        self.erreurs = []

    def _erreur(self, feuille, num, message):
        self.erreurs.append({"feuille": feuille, "ligne": num, "message": message})

    def lire_activites(self):
        resultats = []
        for num, l in self.lignes("Suivi_Activités", 1, self.COLONNES_ACTIVITES):
            code = texte(l["Code TOM2PRO"])
            if not code:
                continue
            try:
                if not self.MOTIF_CODE.match(code):
                    raise ValueError(f"Code TOM2PRO mal formé : {code!r}")
                mg = self.MOTIF_GROUPE.match(texte(l["Groupe Coût"]))
                me = self.MOTIF_ELEMENT.match(texte(l["Element Coût"]))
                if not mg or not me:
                    raise ValueError("Groupe ou élément de coût mal formé")
                budget = decimal_ou_none(l["Budget Pluriannuel"]) or Decimal("0")
                realisation = decimal_ou_none(l["Réalisation Cumulée"]) or Decimal("0")
                forecast = decimal_ou_none(l["Forecast clôture"])
                # La colonne P vaut O par défaut ; on ne garde que les valeurs saisies à la main.
                forecast_saisi = (
                    None if forecast is None or abs(forecast - (budget - realisation)) <= Decimal("0.01")
                    else forecast
                )
                resultats.append({
                    "ligne": num,
                    "code_tom2pro": code,
                    "code_activite": int(l["Code Activité"]),
                    "intitule": texte(l["Intitulé Activité"]),
                    "module": texte(l["Module"]),
                    "intervention": texte(l["Intervention"]),
                    "groupe": {"numero": int(mg.group(1)), "libelle": mg.group(2), "code": mg.group(3)},
                    "element": {"code": me.group(1), "libelle": me.group(2)},
                    "type": texte(l["Type Activité"])[:1],
                    "responsable_pr": texte(l["Responsable PR (UCP)"]),
                    "entite_sr": texte(l["Responsable SR"]),
                    "entite_agmo": texte(l["AGMO"]),
                    "budget_pluriannuel": budget,
                    "realisation_cumulee": realisation,
                    "forecast_reste": forecast_saisi,
                    "indicateur_processus": texte(l["Indicateur Processus"]),
                    "cible": decimal_ou_none(l["Valeur Prévisionnelle Indicateur"]),
                    "resultat_realise": decimal_ou_none(l["Résultats Réalisation Indicateur"]),
                    "details": texte(l["Détails (Nombre, dates, lieu)"]),
                    "cause_ecarts": texte(l["Cause Écarts"]),
                    "mesure_attenuation": texte(l["Mesure Atténuation"]),
                    "statut_excel": texte(l.get("Statut Activité (auto depuis tâches)")),
                })
            except (ValueError, TypeError) as e:
                self._erreur("Suivi_Activités", num, str(e))
        return resultats

    def lire_taches(self):
        resultats = []
        for num, l in self.lignes("Suivi_Tâches", 1, self.COLONNES_TACHES):
            if l["Code Activité"] is None:
                continue
            try:
                m = self.MOTIF_TACHE.match(texte(l["Tâche Clé"]))
                if not m:
                    raise ValueError(f"Tâche clé non reconnue : {l['Tâche Clé']!r}")
                resultats.append({
                    "ligne": num,
                    "code_activite": int(l["Code Activité"]),
                    "type": m.group(1),
                    "ordre": int(m.group(2)),
                    "date_prevue": date_ou_none(l["Date Prévisionnelle (à saisir)"]),
                    "date_realisation": date_ou_none(l["Date Réalisation (à saisir)"]),
                    "observation": texte(l["Observation / Écart"]),
                })
            except (ValueError, TypeError) as e:
                self._erreur("Suivi_Tâches", num, str(e))
        return resultats
