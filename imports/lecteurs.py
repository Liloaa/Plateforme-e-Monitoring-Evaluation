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


VALEURS_VIDES = {"nan", "none", "null", "n/a", "#n/a"}


def texte(v):
    """Nettoie une cellule texte. « nan », « None »… (traces d'anciens scripts) deviennent vides."""
    if v is None:
        return ""
    t = re.sub(r"\s+", " ", str(v)).strip()
    return "" if t.lower() in VALEURS_VIDES else t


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
        from pathlib import Path
        p = Path(chemin)
        if not p.exists():
            raise FormatInvalide(f"Fichier introuvable : {chemin}. Vérifiez le nom (ls donnees_test) et l'extension .xlsx.")
        if p.suffix.lower() not in (".xlsx", ".xlsm"):
            raise FormatInvalide(f"« {p.name} » n'est pas un fichier .xlsx. Si c'est un .xls, ouvrez-le dans Excel "
                                 "et enregistrez-le au format .xlsx.")
        try:
            # data_only=True : on lit les valeurs calculées des formules (RG10).
            self.classeur = openpyxl.load_workbook(chemin, data_only=True, read_only=True)
        except Exception as e:
            raise FormatInvalide(f"Impossible d'ouvrir « {p.name} » : {e}")
        try:
            self.verifier_format()
        except FormatInvalide:
            self.classeur.close()
            raise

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

    def verifier_format(self):
        feuilles = self.classeur.sheetnames
        if "Listes_Taches" not in feuilles and "Listes_Taches_Rectifiees" in feuilles:
            raise FormatInvalide("Cette édition contient « Listes_Taches_Rectifiees », avec une liste commune de statuts. "
                                 "Utilisez le Plan-Suivi avec « Listes_Taches », qui associe un statut à chaque étape par type.")
        super().verifier_format()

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


def texte_long(v):
    """Comme texte(), mais garde les retours à la ligne (puces « • » des recommandations)."""
    if v is None:
        return ""
    lignes = [re.sub(r"[ \t\xa0]+", " ", l).strip() for l in str(v).replace("\r", "").split("\n")]
    t = "\n".join(l for l in lignes if l)
    return "" if t.lower() in VALEURS_VIDES else t


class LecteurRecommandations(Lecteur):
    """Tableau de suivi des recommandations (CS8) : une ligne par recommandation à partir de la ligne 5.
    Les colonnes J (jours restants) et K (urgence) sont des formules : e-M&E les recalcule (RG14)."""
    feuilles_attendues = ("Tableau de suivi",)
    ENTETES = ["N°", "Axe", "Sous-thème", "Constat", "Recommandations", "Responsable(s)",
               "Responsables / Leads UCP", "Échéance (texte du rapport)", "Date indicative"]

    def verifier_format(self):
        super().verifier_format()
        ws = self.classeur["Tableau de suivi"]
        entetes = [texte(c) for c in next(ws.iter_rows(min_row=4, max_row=4, max_col=9, values_only=True))]
        if entetes != self.ENTETES:
            raise FormatInvalide(f"Ligne 4 inattendue : {entetes}. Attendu : {self.ENTETES}.")

    def titre(self):
        t = texte(self.classeur["Tableau de suivi"]["A1"].value)
        return t.split("—", 1)[1].strip() if "—" in t else t

    def lire(self):
        lignes, erreurs = [], []
        ws = self.classeur["Tableau de suivi"]
        for n, r in enumerate(ws.iter_rows(min_row=5, max_col=13, values_only=True), start=5):
            if r[0] is None or texte(r[0]) == "":
                continue
            try:
                d = {
                    "ligne": n, "numero": int(r[0]), "axe": texte(r[1]), "sous_theme": texte(r[2]),
                    "constat": texte_long(r[3]), "recommandations": texte_long(r[4]),
                    "texte_responsables": texte(r[5]), "lead": texte(r[6]), "echeance_texte": texte(r[7]),
                    "date_indicative": date_ou_none(r[8]), "statut": texte(r[11]) or "Non démarré",
                    "commentaire": texte_long(r[12]),
                }
            except (ValueError, TypeError) as e:
                erreurs.append({"feuille": "Tableau de suivi", "ligne": n, "message": str(e)})
                continue
            if not d["axe"]:
                erreurs.append({"feuille": "Tableau de suivi", "ligne": n, "message": "Axe vide."})
            if not d["lead"]:
                erreurs.append({"feuille": "Tableau de suivi", "ligne": n, "message": "Lead UCP (colonne G) vide."})
            lignes.append(d)
        return lignes, erreurs


# --- GC7 (Suivi budgétaire cumulé, export TOM²PRO) -----------------------------------------

MOIS = {"jan": 1, "fev": 2, "fév": 2, "mar": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "aou": 8, "aoû": 8,
        "sep": 9, "oct": 10, "nov": 11, "dec": 12, "déc": 12}


def _mois(mot):
    mot = mot.lower().strip(".")
    for prefixe in sorted(MOIS, key=len, reverse=True):
        if mot.startswith(prefixe):
            return MOIS[prefixe]
    return None


def periode_depuis_entete(entete):
    """« Réalisations A1\\nJuillet au déc 2024 » -> ("A1", "Juillet au déc 2024", date(2024,7,1), date(2024,12,31))."""
    import calendar
    m = re.match(r"\s*R[ée]alisations?\s+(A\d+)\s*(.*)", entete, re.S | re.I)
    if not m:
        return None
    code, libelle = m.group(1).upper(), re.sub(r"\s+", " ", m.group(2)).strip()
    mots = re.findall(r"[A-Za-zÀ-ÿ]+|\d{4}", libelle)
    annees = [int(x) for x in mots if x.isdigit()]
    mois = [_mois(x) for x in mots if not x.isdigit() and _mois(x)]
    if not annees or len(mois) < 2:
        raise FormatInvalide(f"Période illisible dans l'en-tête « {entete} » (attendu : « Réalisations A4 Juillet au déc 2026 »).")
    an_fin = annees[-1]
    an_debut = annees[0] if len(annees) > 1 else (an_fin if mois[0] <= mois[-1] else an_fin - 1)
    debut = date(an_debut, mois[0], 1)
    fin = date(an_fin, mois[-1], calendar.monthrange(an_fin, mois[-1])[1])
    return code, libelle, debut, fin


class LecteurGC7:
    """Feuille CUMUL : Code | Libellé | Budget réduit | Réalisations A1..An | Cumul | Restant | Explications.
    Les autres feuilles (export brut TOM²PRO) ne sont pas lues."""
    FEUILLE = "CUMUL"

    def __init__(self, chemin):
        from pathlib import Path
        p = Path(chemin)
        self.nom = p.name
        if not p.exists():
            raise FormatInvalide(f"Fichier introuvable : {chemin}. Vérifiez le nom et l'extension (.xls ou .xlsx).")
        try:
            if p.suffix.lower() == ".xls":
                import xlrd
                wb = xlrd.open_workbook(str(p))
                if self.FEUILLE not in wb.sheet_names():
                    raise FormatInvalide(f"Feuille « {self.FEUILLE} » absente (feuilles : {', '.join(wb.sheet_names())}).")
                sh = wb.sheet_by_name(self.FEUILLE)
                self.lignes = [sh.row_values(r) for r in range(sh.nrows)]
            elif p.suffix.lower() in (".xlsx", ".xlsm"):
                with p.open("rb") as fichier:
                    wb = openpyxl.load_workbook(fichier, data_only=True, read_only=True)
                    try:
                        if self.FEUILLE not in wb.sheetnames:
                            raise FormatInvalide(f"Feuille « {self.FEUILLE} » absente (feuilles : {', '.join(wb.sheetnames)}).")
                        self.lignes = [list(r) for r in wb[self.FEUILLE].iter_rows(values_only=True)]
                    finally:
                        wb.close()
            else:
                raise FormatInvalide(f"« {p.name} » : format non pris en charge (attendu .xls ou .xlsx).")
        except FormatInvalide:
            raise
        except Exception as e:
            raise FormatInvalide(f"Impossible d'ouvrir « {p.name} » : {e}")
        self._lire_entete()

    def _lire_entete(self):
        for i, l in enumerate(self.lignes[:15]):
            if texte(l[0]) == "Code" and texte(l[1]).startswith("Libell"):
                self.ligne_entete = i
                entete = [str(c or "") for c in l]
                break
        else:
            raise FormatInvalide("Ligne d'en-tête « Code | Libellé | Budget… » introuvable dans la feuille CUMUL.")
        self.periodes, self.col_periodes = [], []
        for j, e in enumerate(entete):
            p = periode_depuis_entete(e)
            if p:
                self.periodes.append(p)
                self.col_periodes.append(j)
        if not self.periodes:
            raise FormatInvalide("Aucune colonne « Réalisations A1, A2… » trouvée.")
        bas = [e.upper() for e in entete]
        self.col_budget = next((j for j, e in enumerate(bas) if "BUDGET" in e and "RESTANT" not in e), None)
        self.col_cumul = next((j for j, e in enumerate(bas) if "CUMUL" in e and "REALIS" in e.replace("É", "E")), None)
        self.col_expl_periode = next((j for j, e in enumerate(bas) if "EXPLICATION" in e and "PERIO" in e.replace("É", "E")), None)
        self.col_expl_cumul = next((j for j, e in enumerate(bas) if "EXPLICATION" in e and "CUMUL" in e), None)
        if self.col_budget is None or self.col_cumul is None:
            raise FormatInvalide("Colonnes « BUDGET REDUIT » ou « Réalisations CUMULEES » introuvables.")

    @staticmethod
    def _nombre(v):
        if v in (None, ""):
            return Decimal("0")
        if isinstance(v, str):
            v = v.replace("\xa0", "").replace(" ", "").replace(",", ".")
        return Decimal(str(v)).quantize(Decimal("0.01"))

    def lire(self):
        """Renvoie (lignes, total_fichier, erreurs, avertissements)."""
        lignes, erreurs, avert, total = [], [], [], None
        for n, l in enumerate(self.lignes[self.ligne_entete + 1:], start=self.ligne_entete + 2):
            l = list(l) + [""] * 20
            code = texte(l[0])
            if not code and texte(l[1]).lower() == "total":
                total = {"budget": self._nombre(l[self.col_budget]), "cumul": self._nombre(l[self.col_cumul])}
                continue
            if not code:
                continue
            if not re.fullmatch(r"[HN]\d{3}", code):
                erreurs.append({"ligne": n, "message": f"Code « {code} » invalide (H ou N + 3 chiffres)."})
                continue
            try:
                d = {"ligne": n, "code": code, "libelle": texte(l[1]), "budget": self._nombre(l[self.col_budget]),
                     "montants": [self._nombre(l[j]) for j in self.col_periodes],
                     "cumul_fichier": self._nombre(l[self.col_cumul])}
            except (InvalidOperation, ValueError):
                erreurs.append({"ligne": n, "message": f"{code} : montant non numérique."})
                continue
            for cle, col in (("expl_periode", self.col_expl_periode), ("expl_cumul", self.col_expl_cumul)):
                v = l[col] if col is not None else ""
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    avert.append(f"{code} (ligne {n}) : un nombre ({v:,.2f}) se trouve dans une colonne d'explication ; ignoré.")
                    v = ""
                d[cle] = texte(v)
            if abs(sum(d["montants"]) - d["cumul_fichier"]) > Decimal("0.05"):
                erreurs.append({"ligne": n, "message": f"{code} : la somme des périodes ({sum(d['montants'])}) "
                                                       f"≠ cumul du fichier ({d['cumul_fichier']})."})
            lignes.append(d)
        codes = [d["code"] for d in lignes]
        for c in sorted({c for c in codes if codes.count(c) > 1}):
            erreurs.append({"ligne": "-", "message": f"Code {c} en double."})
        if total:
            somme = sum(d["cumul_fichier"] for d in lignes)
            if abs(somme - total["cumul"]) > Decimal("1"):
                erreurs.append({"ligne": "Total", "message": f"Total du fichier ({total['cumul']}) ≠ somme des lignes ({somme})."})
        return lignes, total, erreurs, avert


# --- Découpage administratif (COD-AB OCHA) et RMA (export DHIS2) ---------------------------

import unicodedata


def cle_nom(v):
    """Clé de comparaison des noms de lieux : sans accents, casse ni ponctuation."""
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _feuille_dicts(ws):
    it = ws.iter_rows(values_only=True)
    entete = [cle_nom(c) for c in next(it)]
    for n, r in enumerate(it, start=2):
        if r is None or all(c in (None, "") for c in r):
            continue
        yield n, dict(zip(entete, r))


class LecteurDecoupage:
    """Fichier mdg_admin_boundaries.xlsx (OCHA COD-AB) : pays, 24 régions, districts, communes, fokontany
    (feuille mdg_admin4) et coordonnées du centre de chaque zone (mdg_adminpoints)."""
    FEUILLES = ("mdg_admin0", "mdg_admin1", "mdg_admin2", "mdg_admin3", "mdg_admin4", "mdg_adminpoints")

    def __init__(self, chemin):
        from pathlib import Path
        if not Path(chemin).exists():
            raise FormatInvalide(f"Fichier introuvable : {chemin}.")
        try:
            self.classeur = openpyxl.load_workbook(chemin, data_only=True, read_only=True)
        except Exception as e:
            raise FormatInvalide(f"Impossible d'ouvrir le fichier : {e}")
        manquantes = [f for f in self.FEUILLES if f not in self.classeur.sheetnames]
        if manquantes:
            raise FormatInvalide(f"Feuille(s) manquante(s) : {', '.join(manquantes)}")

    def lire(self):
        zones = []
        for niveau in range(0, 5):
            for _, d in _feuille_dicts(self.classeur[f"mdg_admin{niveau}"]):
                zones.append({"niveau": niveau, "pcode": texte(d.get(f"adm{niveau} pcode")),
                              "nom": texte(d.get(f"adm{niveau} name")),
                              "parent": texte(d.get(f"adm{niveau - 1} pcode")) if niveau else ""})
        points = {}
        for _, d in _feuille_dicts(self.classeur["mdg_adminpoints"]):
            niveau = int(d.get("admin level") or 0)
            if niveau > 4:
                continue
            pcode = texte(d.get(f"adm{niveau} pcode")) if niveau else "MG"
            try:
                points[pcode] = (float(d["x coord"]), float(d["y coord"]))
            except (TypeError, ValueError, KeyError):
                pass
        return zones, points


class LecteurRMA:
    """Export RMA (DHIS2) : feuilles « RMA Comm » (fokontany) et « RMA CSB » (formations sanitaires).
    La colonne REGION n'est pas utilisée : la région se déduit du district (RG11)."""
    FEUILLES = {"communautaire": "RMA Comm", "csb": "RMA CSB"}

    def __init__(self, chemin):
        from pathlib import Path
        self.chemin = Path(chemin)
        self.nom = self.chemin.name
        if not self.chemin.exists():
            raise FormatInvalide(f"Fichier introuvable : {chemin}.")

    @staticmethod
    def _entier(v):
        """Nombre, ou None si la cellule contient un commentaire (« EN DOUBLE », « centre fermé »…)."""
        if v in (None, ""):
            return 0
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return None

    def lignes(self):
        """Génère (niveau, n°ligne, dict) ou lève FormatInvalide si une colonne manque."""
        try:
            with self.chemin.open("rb") as fichier:
                classeur = openpyxl.load_workbook(fichier, data_only=True, read_only=True)
                try:
                    yield from self._lignes(classeur)
                finally:
                    classeur.close()
        except FormatInvalide:
            raise
        except Exception as e:
            raise FormatInvalide(f"Impossible de lire « {self.nom} » : {e}") from e

    def _lignes(self, classeur):
        feuilles = {niveau: feuille for niveau, feuille in self.FEUILLES.items()
                    if feuille in classeur.sheetnames}
        if not feuilles:
            raise FormatInvalide(f"Aucune feuille « RMA Comm » ou « RMA CSB » dans « {self.nom} ».")
        for niveau, feuille in feuilles.items():
            ws = classeur[feuille]
            entete = [cle_nom(c) for c in next(ws.iter_rows(max_row=1, values_only=True))]
            def col(*noms):
                for nom in noms:
                    if nom in entete:
                        return entete.index(nom)
                raise FormatInvalide(f"Feuille « {feuille} » : colonne « {noms[0]} » introuvable.")
            c = {
                "district": col("district"), "commune": col("commune"), "periode": col("periodcode"),
                "attendu": col("rma attendu"), "recu": col("rma recu"), "a_temps": col("rma prompt"),
                "uid": col("uid fokontany") if niveau == "communautaire" else col("uid fs"),
                "nom": col("fokontany") if niveau == "communautaire" else col("fs"),
            }
            if niveau == "communautaire":
                c["rattachement"] = col("csb rattachement")
            else:
                c["type"] = col("type")
            for n, r in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                if not r or r[c["uid"]] in (None, ""):
                    continue
                yield niveau, n, {
                    "district": texte(r[c["district"]]), "commune": texte(r[c["commune"]]),
                    "periode": texte(r[c["periode"]]).split(".")[0], "uid": texte(r[c["uid"]]),
                    "nom": texte(r[c["nom"]]), "attendu": self._entier(r[c["attendu"]]),
                    "recu": self._entier(r[c["recu"]]), "a_temps": self._entier(r[c["a_temps"]]),
                    "rattachement": texte(r[c["rattachement"]]) if "rattachement" in c else "",
                    "type": texte(r[c["type"]]) if "type" in c else "",
                    "brut": " / ".join(texte(r[c[k]]) for k in ("attendu", "recu", "a_temps")),
                }
