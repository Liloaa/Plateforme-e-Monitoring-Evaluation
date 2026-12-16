"""Exports Excel : fichier valide, mêmes filtres et même périmètre que l'écran."""
import io

import openpyxl
from django.urls import reverse

from activites.tests import BaseActivite
from comptes.models import Utilisateur


def ouvrir(r):
    assert r.status_code == 200, r.status_code
    assert r["Content-Type"].startswith("application/vnd.openxmlformats")
    return openpyxl.load_workbook(io.BytesIO(r.content))


class ExportsTests(BaseActivite):
    def setUp(self):
        super().setUp()
        self.admin = Utilisateur.objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True,
                                                     doit_changer_mdp=False)

    def codes(self, wb):
        ws = wb["Suivi_Activités"]
        return [r[0] for r in ws.iter_rows(min_row=6, values_only=True) if r[0] and r[0] != "Total"]

    def test_activites_perimetre_et_filtres(self):
        self.client.force_login(self.agmo)
        wb = ouvrir(self.client.get(reverse("export_activites")))
        self.assertEqual(self.codes(wb), [self.activite.code_tom2pro])
        self.assertEqual(wb["Tâches"].max_row - 1, self.activite.taches.count())
        wb = ouvrir(self.client.get(reverse("export_activites"), {"statut": "Terminée"}))
        self.assertEqual(self.codes(wb), [])
        self.assertIn("Statut : Terminée", wb["Suivi_Activités"]["A2"].value)

    def test_tableau_de_bord(self):
        self.client.force_login(self.agmo)
        wb = ouvrir(self.client.get(reverse("export_tableau_de_bord")))
        self.assertIn("Synthèse", wb.sheetnames)
        self.assertIn("Statut par module", wb.sheetnames)
        valeurs = {r[0]: r[1] for r in wb["Synthèse"].iter_rows(min_row=6, values_only=True)}
        self.assertEqual(valeurs["Nombre d'activités"], 1)

    def test_budget_recommandations_rma(self):
        self.client.force_login(self.admin)
        self.assertIn("CUMUL", ouvrir(self.client.get(reverse("export_budget"))).sheetnames)
        self.assertIn("Historique du suivi", ouvrir(self.client.get(reverse("export_recommandations"))).sheetnames)
        self.assertIn("Par mois", ouvrir(self.client.get(reverse("export_rma"))).sheetnames)

    def test_connexion_obligatoire(self):
        r = self.client.get(reverse("export_activites"))
        self.assertEqual(r.status_code, 302)

    def test_bouton_present(self):
        self.client.force_login(self.agmo)
        r = self.client.get(reverse("mes_activites"), {"statut": "En cours"})
        self.assertContains(r, reverse("export_activites") + "?statut=")
        self.assertContains(r, "Imprimer / PDF")
