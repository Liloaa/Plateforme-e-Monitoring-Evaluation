"""Test de recette : e-M&E doit retrouver exactement les chiffres du fichier Excel.

Déposez Plan-Suivi-SRPS-CS7.xlsx dans le dossier donnees_test/ (ou indiquez son
chemin dans la variable EME_FICHIER_PLAN_SUIVI). Sans fichier, le test est ignoré.
"""
import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import openpyxl
from django.conf import settings
from django.test import SimpleTestCase, TestCase
from unittest import skipUnless

from activites.models import Activite, Tache
from tableaux_de_bord.services import indicateurs, indicateurs_par_axe

from .services import importer_listes_taches, importer_plan_suivi

FICHIER = Path(os.environ.get(
    "EME_FICHIER_PLAN_SUIVI", settings.BASE_DIR / "donnees_test" / "Plan-Suivi-SRPS-CS7.xlsx"
))


def arrondi(x, n=2):
    return Decimal(x).quantize(Decimal(1).scaleb(-n))


@skipUnless(FICHIER.exists(), f"Fichier de recette absent : {FICHIER}")
class RecettePlanSuiviTests(TestCase):
    """Valeurs de référence lues dans le fichier Excel (feuilles Dashboard et Forecast Cloture)."""

    @classmethod
    def setUpTestData(cls):
        importer_listes_taches(FICHIER)
        cls.rapport = importer_plan_suivi(FICHIER, aujourd_hui=date(2026, 12, 10))
        cls.ind = indicateurs(Activite.objects.all())

    def test_aucune_erreur_d_import(self):
        self.assertEqual(self.rapport["erreurs"], [])

    def test_volumes(self):
        self.assertEqual(Activite.objects.count(), 67)
        self.assertEqual(Tache.objects.count(), 735)

    def test_statuts_identiques_a_excel(self):
        self.assertEqual(self.rapport["statuts_differents"], [])
        self.assertEqual(self.ind["par_statut"], {"Terminée": 38, "En cours": 16, "Initiée": 7, "Abandonnée": 6})

    def test_dashboard_total(self):
        self.assertEqual(self.ind["budget_pluriannuel"], Decimal("4038685.47"))
        self.assertEqual(self.ind["realisation_cumulee"], Decimal("2658087.19"))
        self.assertEqual(self.ind["budget_restant"], Decimal("1380598.28"))
        self.assertEqual(arrondi(self.ind["taux_absorption"] * 100), Decimal("65.82"))
        self.assertEqual(self.ind["cloturees"], 44)
        self.assertEqual(self.ind["restantes"], 23)
        self.assertEqual(arrondi(self.ind["taux_cloture"] * 100), Decimal("65.67"))
        self.assertEqual(arrondi(self.ind["performance"] * 100), Decimal("43.22"))

    def test_forecast_cloture(self):
        # Décision du 28/12/2026 : forecast = budget restant − engagement (aucun engagement à l'import),
        # donc réalisation prévisionnelle = budget et reliquat nul. (Excel : 3 879 562,04 et 159 123,43.)
        self.assertEqual(self.ind["realisation_previsionnelle"], Decimal("4038685.47"))
        self.assertEqual(self.ind["reliquat"], Decimal("0"))

    def test_dashboard_par_module(self):
        m = indicateurs_par_axe(Activite.objects.all(), "module")
        gp = m["Gestion de programme"]
        self.assertEqual(gp["budget_pluriannuel"], Decimal("1717171.36"))
        self.assertEqual(gp["realisation_cumulee"], Decimal("1342819.22"))
        self.assertEqual((gp["nombre_activites"], gp["cloturees"]), (12, 7))
        commu = m["SRPS: renforcement des systèmes communautaires"]
        self.assertEqual(arrondi(commu["taux_absorption"] * 100), Decimal("14.97"))
        self.assertEqual(commu["cloturees"], 0)

    def test_simulation_n_enregistre_rien(self):
        avant = Activite.objects.count()
        Activite.objects.all().delete()
        rapport = importer_plan_suivi(FICHIER, simuler=True)
        self.assertTrue(rapport.get("simulation"))
        self.assertEqual(Activite.objects.count(), 0)
        self.assertNotEqual(avant, 0)


class NettoyageTests(TestCase):
    def test_nan_devient_vide(self):
        from .lecteurs import texte
        self.assertEqual(texte("nan"), "")
        self.assertEqual(texte(" NaN "), "")
        self.assertEqual(texte("  Antananarivo   et  Toliara "), "Antananarivo et Toliara")

    @skipUnless(FICHIER.exists(), "Fichier de recette absent")
    def test_aucun_nan_apres_import(self):
        importer_listes_taches(FICHIER)
        importer_plan_suivi(FICHIER)
        self.assertFalse(Activite.objects.filter(details__iexact="nan").exists())


class FormatListesTachesTests(SimpleTestCase):
    def test_message_pour_la_variante_avec_une_liste_commune_de_statuts(self):
        from .lecteurs import FormatInvalide, LecteurListesTaches

        with TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "ancienne-edition.xlsx"
            wb = openpyxl.Workbook()
            wb.active.title = "Listes_Taches_Rectifiees"
            wb.save(chemin)
            with self.assertRaisesMessage(FormatInvalide, "Utilisez le Plan-Suivi avec « Listes_Taches »"):
                LecteurListesTaches(chemin)
