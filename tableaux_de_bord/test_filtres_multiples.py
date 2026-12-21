"""Cahier des charges, ch. 6 : filtres à choix multiples, élément de coût (enfant du groupe), période A1/A2/A3."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from activites.tests import BaseActivite
from budget.models import LigneBudgetaire, Periode, Realisation
from tableaux_de_bord.views import calculer, choix_elements, valeurs


class FiltresMultiplesTests(BaseActivite):
    def test_valeurs_virgules_ou_repetees(self):
        from django.http import QueryDict
        self.assertEqual(valeurs({"module": "1, 3"}, "module"), ["1", "3"])
        self.assertEqual(valeurs(QueryDict("module=1&module=3,4"), "module"), ["1", "3", "4"])
        self.assertEqual(valeurs({}, "module"), [])

    def test_plusieurs_valeurs_ou_et_element(self):
        a = self.activite
        mod = str(a.intervention.module_id)
        self.assertEqual(calculer({"module": f"{mod},99999"})[1]["nombre_activites"], 1)
        self.assertEqual(calculer({"module": "99999"})[1]["nombre_activites"], 0)
        el = a.element_cout
        self.assertEqual(calculer({"element": el.code})[1]["nombre_activites"], 1)
        self.assertEqual(calculer({"element": el.code, "agmo": "AUTRE"})[1]["nombre_activites"], 0)  # ET entre filtres
        self.assertIn((el.code, f"{el.code} {el.libelle}"), choix_elements([el.groupe.code]))
        self.assertEqual(choix_elements(["GROUPE-INCONNU"]), [])

    def test_periode_filtre_financier(self):
        a = self.activite
        p1 = Periode.objects.create(programme=a.programme, code="A1", date_debut=date(2024, 7, 1), date_fin=date(2024, 12, 31))
        Periode.objects.create(programme=a.programme, code="A2", date_debut=date(2025, 1, 1), date_fin=date(2025, 12, 31))
        ligne = LigneBudgetaire.objects.create(programme=a.programme, code=a.code_tom2pro, libelle="x", activite=a)
        Realisation.objects.create(ligne=ligne, periode=p1, montant=Decimal("150"))
        t = calculer({"periode": "A1"})[1]
        self.assertEqual((t["nombre_activites"], t["gc7_periode"]), (1, Decimal("150")))
        self.assertEqual(calculer({"periode": "A2"})[1]["nombre_activites"], 0)
        self.client.force_login(self.agmo)
        d = self.client.get(reverse("api_tableau_de_bord"), {"periode": "A1,A2"}).json()
        self.assertEqual(d["total"]["gc7_periode"], 150.0)
        r = self.client.get(reverse("mes_activites"), {"statut": [a.statut, "Terminée"], "periode": "A1"})
        self.assertContains(r, a.code_tom2pro)
        # Aucun commentaire de gabarit ne doit fuiter dans la page (bug {# #} sur plusieurs lignes).
        self.assertNotContains(r, "{#")
        self.assertContains(r, 'class="filtre-multiple"', count=8)

    def test_type_et_statut_sur_la_liste_les_tableaux_et_les_exports(self):
        from exports.tests import ouvrir

        self.client.force_login(self.agmo)
        a = self.activite
        for type_, statut, attendu in ((a.type.code, a.statut, 1), ("AUTRE", a.statut, 0),
                                      (a.type.code, "Abandonnée", 0)):
            with self.subTest(type=type_, statut=statut):
                params = {"type": ["INCONNU", type_], "statut": statut}
                liste = self.client.get(reverse("mes_activites"), params)
                self.assertEqual(len(liste.context["lignes"]), attendu)
                tableau = self.client.get(reverse("api_tableau_de_bord"), params).json()
                self.assertEqual(tableau["total"]["nombre_activites"], attendu)
                taches = self.client.get(reverse("api_taches"), params).json()
                self.assertEqual(taches["total"]["nb_activites"], attendu)
                export = ouvrir(self.client.get(reverse("export_tableau_de_bord"), params))
                valeurs = dict(export["Synthèse"].iter_rows(min_row=6, max_col=2, values_only=True))
                self.assertEqual(valeurs["Nombre d'activités"], attendu)
