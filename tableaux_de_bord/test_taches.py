"""Cahier des charges, ch. 10 : tableau de bord des tâches (KPIs, barres empilées par type, Gantt T1–T10)."""
from datetime import date, timedelta
from io import BytesIO

from django.urls import reverse
from openpyxl import load_workbook

from activites import services
from activites.models import Tache
from activites.tests import BaseActivite
from referentiels.choix import StatutActivite
from tableaux_de_bord.taches import calculer_taches, etat_tache

AUJ = date(2026, 12, 15)


class EtatTacheTests(BaseActivite):
    def t(self, p=None, r=None):
        return Tache(date_prevue=p, date_realisation=r)

    def test_etats(self):
        ec = StatutActivite.EN_COURS
        self.assertEqual(etat_tache(self.t(AUJ, AUJ), ec, AUJ), "a_temps")
        self.assertEqual(etat_tache(self.t(AUJ, AUJ + timedelta(1)), ec, AUJ), "realisee_retard")
        self.assertEqual(etat_tache(self.t(None, AUJ), ec, AUJ), "realisee")
        self.assertEqual(etat_tache(self.t(AUJ - timedelta(1)), ec, AUJ), "en_retard")
        self.assertEqual(etat_tache(self.t(AUJ + timedelta(30)), ec, AUJ), "bientot")
        self.assertEqual(etat_tache(self.t(AUJ + timedelta(31)), ec, AUJ), "a_venir")
        self.assertEqual(etat_tache(self.t(), ec, AUJ), "non_planifiee")
        # Activité close : une étape non réalisée n'est plus attendue, même en retard (règle RG3 du délai).
        self.assertEqual(etat_tache(self.t(AUJ - timedelta(1)), StatutActivite.TERMINEE, AUJ), "sans_objet")
        self.assertEqual(etat_tache(self.t(AUJ - timedelta(5), AUJ), StatutActivite.TERMINEE, AUJ), "realisee_retard")


class TableauTachesTests(BaseActivite):
    def preparer(self):
        a = self.activite
        Tache.objects.filter(activite=a, etape__ordre=1).update(date_prevue=AUJ - timedelta(10), date_realisation=AUJ - timedelta(12))
        Tache.objects.filter(activite=a, etape__ordre=2).update(date_prevue=AUJ - timedelta(3))
        Tache.objects.filter(activite=a, etape__ordre=3).update(date_prevue=AUJ + timedelta(10))
        a.refresh_from_db()
        services.recalculer(a, AUJ)

    def test_calcul(self):
        self.preparer()
        d = calculer_taches({}, aujourd_hui=AUJ)
        t = d["total"]
        self.assertEqual((t["nb_activites"], t["taches"], t["realisees"], t["activites_en_retard"]), (1, 12, 1, 1))
        self.assertEqual((t["par_etat"]["a_temps"], t["par_etat"]["en_retard"], t["par_etat"]["bientot"],
                          t["par_etat"]["non_planifiee"]), (1, 1, 1, 9))
        self.assertEqual(t["taux_a_temps"], 1.0)
        bloc = d["types"][0]
        self.assertEqual((bloc["code"], len(bloc["etapes"]), bloc["etapes"][0]["code"]), ("F", 12, "T1"))
        ligne = bloc["lignes"][0]
        self.assertEqual(ligne["code"], "N001")
        self.assertEqual([c["etat"] for c in ligne["cellules"][:4]], ["a_temps", "en_retard", "bientot", "non_planifiee"])
        self.assertEqual([(e["tache"], e["jours"]) for e in d["echeances"]], [("T2", -3), ("T3", 10)])
        # Filtre par type d'activité, et filtres du tableau de bord (ET).
        self.assertEqual(calculer_taches({"type": "S"}, aujourd_hui=AUJ)["total"]["nb_activites"], 0)
        self.assertEqual(calculer_taches({"type": "F,S", "agmo": "DGFS/DSSB"}, aujourd_hui=AUJ)["total"]["nb_activites"], 1)
        self.assertEqual(calculer_taches({"type": "F", "agmo": "UCP"}, aujourd_hui=AUJ)["total"]["nb_activites"], 0)

    def test_api_page_et_liens(self):
        self.assertEqual(self.client.get(reverse("api_taches")).status_code, 403)
        self.client.force_login(self.etranger)
        d = self.client.get(reverse("api_taches")).json()
        # Tableau de bord global, mais la fiche n'est proposée qu'aux comptes qui peuvent l'ouvrir.
        self.assertEqual(d["total"]["nb_activites"], 1)
        self.assertFalse(d["types"][0]["lignes"][0]["lien"])
        self.assertIn({"valeur": "F", "libelle": "F : Atelier"}, d["choix"]["type"])
        self.client.force_login(self.agmo)
        self.assertTrue(self.client.get(reverse("api_taches")).json()["types"][0]["lignes"][0]["lien"])
        r = self.client.get(reverse("tableau_taches"))
        self.assertContains(r, 'data-page="tableau-taches"')
        self.assertContains(r, reverse("export_taches"))

    def test_export(self):
        self.preparer()
        self.client.force_login(self.agmo)
        r = self.client.get(reverse("export_taches"), {"type": "F"})
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Synthèse", "Tâches par type", "Activités par type", "Détail des tâches"])
        detail = [row for row in wb["Détail des tâches"].iter_rows(values_only=True) if row and row[0] == "N001"]
        self.assertEqual(len(detail), 12)
        self.assertEqual(detail[0][2], "T1")
