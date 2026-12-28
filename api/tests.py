"""API REST des écrans React : mêmes chiffres que les écrans Django, mêmes protections."""
from datetime import date
from unittest import skipUnless

from django.test import TestCase, override_settings
from django.urls import reverse

from activites.tests import BaseActivite
from budget.tests import FICHIER_GC7
from comptes.models import Utilisateur
from imports.services import importer_listes_taches, importer_plan_suivi
from imports.tests import FICHIER


class ProtectionAPITests(BaseActivite):
    def test_anonyme_refuse(self):
        self.assertEqual(self.client.get(reverse("api_tableau_de_bord")).status_code, 403)

    @override_settings(DOUBLE_AUTHENTIFICATION=True)
    def test_sans_double_authentification_refuse_en_json(self):
        self.client.force_login(self.agmo)
        r = self.client.get(reverse("api_tableau_de_bord"))
        self.assertEqual(r.status_code, 403)
        self.assertIn("Double authentification", r.json()["detail"])

    def test_page_react(self):
        self.client.force_login(self.agmo)
        r = self.client.get(reverse("tableau_de_bord"))
        self.assertContains(r, 'id="racine-react"')
        self.assertContains(r, 'data-page="tableau-de-bord"')
        self.assertContains(r, "frontend/app.js")

    def test_filtres_et_lignes(self):
        self.client.force_login(self.agmo)
        d = self.client.get(reverse("api_tableau_de_bord")).json()
        self.assertEqual([a["cle"] for a in d["axes"]], ["module", "groupe", "agmo", "responsable"])
        self.assertEqual(d["total"]["nombre_activites"], 1)
        module = d["axes"][0]["lignes"][0]["valeur"]
        d2 = self.client.get(reverse("api_tableau_de_bord"), {"module": module}).json()
        self.assertEqual(d2["filtres"]["module"], module)
        self.assertEqual(self.client.get(reverse("api_moi")).json()["identifiant"], self.agmo.username)


@skipUnless(FICHIER.exists(), "Fichier de recette absent")
class RecetteAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        importer_listes_taches(FICHIER)
        importer_plan_suivi(FICHIER, aujourd_hui=date(2026, 12, 10))
        cls.u = Utilisateur.objects.create_user("lecteur", "l@x.mg", "motdepasse123", doit_changer_mdp=False, est_admin_eme=True)

    def test_memes_chiffres_qu_excel(self):
        self.client.force_login(self.u)
        t = self.client.get(reverse("api_tableau_de_bord")).json()["total"]
        self.assertAlmostEqual(t["budget_pluriannuel"], 4038685.47, places=2)
        self.assertAlmostEqual(t["realisation_cumulee"], 2658087.19, places=2)
        self.assertAlmostEqual(t["taux_absorption"], 0.6582, places=4)
        self.assertEqual((t["nombre_activites"], t["cloturees"], t["restantes"]), (67, 44, 23))
        self.assertAlmostEqual(t["performance"], 0.4322, places=4)
        self.assertAlmostEqual(t["reliquat"], 0, places=2)  # sans engagement (décision du 28/12/2026)


@skipUnless(FICHIER.exists() and FICHIER_GC7.exists(), "Fichiers de recette absents")
class RecetteBudgetAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from imports.services import importer_gc7
        importer_listes_taches(FICHIER)
        importer_plan_suivi(FICHIER, aujourd_hui=date(2026, 12, 10))
        importer_gc7(FICHIER_GC7)
        cls.u = Utilisateur.objects.create_user("lecteur", "l@x.mg", "motdepasse123", doit_changer_mdp=False, est_admin_eme=True)

    def test_memes_chiffres_que_le_fichier_gc7(self):
        self.client.force_login(self.u)
        d = self.client.get(reverse("api_budget")).json()
        self.assertAlmostEqual(d["synthese"]["cumul_gc7"], 1639782.33, places=2)
        self.assertEqual([(p["code"], round(p["montant"], 2)) for p in d["periodes"]],
                         [("A1", 231946.33), ("A2", 958567.44), ("A3", 449268.56)])
        self.assertEqual(len(d["ecarts"]), 32)
        self.assertAlmostEqual(sum(g["gc7"] for g in d["groupes"]), 1639782.33, places=2)
        self.assertEqual(len(d["top"]), 10)
        self.assertEqual(d["top"][0]["code"], "N098")

    def test_page_react_et_protection(self):
        self.assertEqual(self.client.get(reverse("api_budget")).status_code, 403)
        self.client.force_login(self.u)
        self.assertContains(self.client.get(reverse("budget_tableau")), 'data-page="tableau-budget"')
