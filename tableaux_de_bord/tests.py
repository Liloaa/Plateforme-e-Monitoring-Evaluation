"""Le tableau de bord doit afficher les mêmes chiffres que la feuille Dashboard d'Excel."""
from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from unittest import skipUnless

from comptes.models import Utilisateur
from imports.services import importer_listes_taches, importer_plan_suivi
from imports.tests import FICHIER


@skipUnless(FICHIER.exists(), "Fichier de recette absent")
class TableauDeBordTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        importer_listes_taches(FICHIER)
        importer_plan_suivi(FICHIER, aujourd_hui=date(2026, 12, 10))
        cls.user = Utilisateur.objects.create_user("lecteur", "l@x.mg", "motdepasse123", doit_changer_mdp=False,
                                                   est_agmo=True)

    def setUp(self):
        self.client.force_login(self.user)

    def test_chiffres_globaux_comme_excel(self):
        r = self.client.get(reverse("tableau_de_bord_classique"))
        t = r.context["t"]
        self.assertEqual(t["budget_pluriannuel"], Decimal("4038685.47"))
        self.assertEqual((t["nombre_activites"], t["cloturees"], t["restantes"]), (67, 44, 23))
        self.assertEqual(t["reliquat"], Decimal("0"))  # sans engagement (décision du 28/12/2026)
        self.assertContains(r, "65,82 %")
        self.assertContains(r, "43,22 %")

    def test_quatre_axes_et_controle(self):
        r = self.client.get(reverse("tableau_de_bord_classique"))
        nb = {tab["cle"]: len(tab["lignes"]) for tab in r.context["tableaux"]}
        self.assertEqual(nb["module"], 6)
        for tab in r.context["tableaux"]:
            self.assertEqual(sum(l["ind"]["nombre_activites"] for l in tab["lignes"]), 67)
            self.assertTrue(all(l["ind"]["controle_ok"] for l in tab["lignes"]))

    def test_filtre_agmo(self):
        r = self.client.get(reverse("tableau_de_bord_classique"), {"agmo": "UCP"})
        self.assertEqual(r.context["t"]["nombre_activites"], 18)


class TauxPondereParModuleTests(TableauDeBordTests):
    def test_colonne_par_module(self):
        r = self.client.get(reverse("tableau_de_bord_classique"))
        modules = {l["libelle"]: l["ind"] for l in r.context["tableaux"][0]["lignes"]}
        self.assertEqual(sum(m["nb_physique"] for m in modules.values()), r.context["t"]["nb_physique"])
        self.assertContains(r, "Réal. physique pondérée")
        self.assertContains(r, "saisis")
