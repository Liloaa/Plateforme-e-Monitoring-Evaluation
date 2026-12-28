"""Suivi budgétaire GC7 : lecture du fichier, import, écarts, corrections et droits."""
import os
import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import skipUnless

import openpyxl
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from activites.tests import BaseActivite
from comptes.models import Utilisateur
from imports.lecteurs import FormatInvalide, periode_depuis_entete
from imports.services import importer_gc7, importer_listes_taches, importer_plan_suivi
from imports.tests import FICHIER as FICHIER_PS

from . import services
from .models import LigneBudgetaire, Periode, Realisation

DOSSIER_RECETTE = Path(settings.BASE_DIR) / "donnees_test"
FICHIER_GC7_STANDARD = DOSSIER_RECETTE / "Suivi-budgetaire-GC7.xls"
FICHIER_GC7 = Path(os.environ.get(
    "EME_FICHIER_GC7",
    FICHIER_GC7_STANDARD if FICHIER_GC7_STANDARD.exists()
    else DOSSIER_RECETTE / "Suivi budgétaire GC7 CUMULE 06 08 26.xls",
))


def fichier_gc7(lignes, periodes=("Réalisations A1\nJuillet au déc 2024", "Réalisations A2\nJan au déc 2025"), total=True):
    """Fabrique un petit GC7 (.xlsx) : lignes = [(code, libellé, budget, [montants], cumul)]."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "CUMUL"
    ws.append(["UCP"])
    ws.append(["Code", "Libellé", "BUDGET REDUIT 3 ANNEES", *periodes, "Réalisations CUMULEES",
               "BUDGET RESTANT 3 ANNEES", "EXPLICATION DES ECARTS PERIODE", "EXPLICATION DES ECARTS CUMULES"])
    for code, lib, budget, montants, cumul in lignes:
        ws.append([code, lib, budget, *montants, cumul, budget - cumul, "", ""])
    if total:
        ws.append(["", "Total", sum(l[2] for l in lignes), *[""] * len(periodes), sum(l[4] for l in lignes)])
    f = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    wb.save(f.name)
    return f.name


class PeriodeTests(SimpleTestCase):
    def test_entetes(self):
        self.assertEqual(periode_depuis_entete("Réalisations A1\nJuillet au déc 2024"),
                         ("A1", "Juillet au déc 2024", date(2024, 7, 1), date(2024, 12, 31)))
        self.assertEqual(periode_depuis_entete("Réalisations A3\nJan au JUIN 2026")[2:],
                         (date(2026, 1, 1), date(2026, 6, 30)))
        self.assertEqual(periode_depuis_entete("Réalisations A4 Juillet au décembre 2026")[2:],
                         (date(2026, 7, 1), date(2026, 12, 31)))
        self.assertIsNone(periode_depuis_entete("Réalisations CUMULEES"))
        with self.assertRaises(FormatInvalide):
            periode_depuis_entete("Réalisations A5 bientôt")


class ImportGC7Tests(BaseActivite):
    def setUp(self):
        super().setUp()
        self.admin = Utilisateur.objects.create_user("adm", "a@x.mg", "motdepasse123", est_admin_eme=True,
                                                     doit_changer_mdp=False)
        self.code = self.activite.code_tom2pro
        self.budget = float(self.activite.budget_pluriannuel)

    def importer(self, montants=(100, 50), **kw):
        f = fichier_gc7([(self.code, "Ligne test", self.budget, list(montants), sum(montants)),
                         ("N999", "Ligne vide", 0, [0, 0], 0)], **kw)
        return importer_gc7(f, programme=self.prog)

    def test_import_et_ecart(self):
        r = self.importer()
        self.assertEqual(r["erreurs"], [])
        self.assertEqual(list(Periode.objects.values_list("code", flat=True)), ["A1", "A2"])
        ligne = LigneBudgetaire.objects.get(code=self.code)
        self.assertEqual(ligne.activite, self.activite)
        self.assertEqual(services.cumul(ligne), Decimal("150"))
        self.assertEqual(services.ecart(ligne), self.activite.realisation_cumulee - 150)
        self.assertFalse(services.ligne_utile(LigneBudgetaire.objects.get(code="N999")))

    def test_filtres_du_tableau_et_export_gc7(self):
        from exports.tests import ouvrir

        self.importer()
        self.client.force_login(self.admin)
        a = self.activite
        filtres = {"programme": self.prog.pk, "module": a.intervention.module_id,
                   "groupe": a.element_cout.groupe.code, "element": a.element_cout.code, "periode": "A2"}
        donnees = self.client.get(reverse("api_budget"), filtres).json()
        self.assertEqual(donnees["synthese"]["nb_lignes"], 1)
        self.assertEqual(donnees["synthese"]["cumul_gc7"], 150)
        self.assertEqual([(p["code"], p["montant"]) for p in donnees["periodes"]], [("A2", 50)])
        feuille = ouvrir(self.client.get(reverse("export_budget"), filtres))["CUMUL"]
        self.assertEqual([c.value for c in feuille[feuille.max_row]][4:6], [50, 150])
        donnees = self.client.get(reverse("api_budget"), {**filtres, "module": "inconnu"}).json()
        self.assertEqual(donnees["synthese"]["nb_lignes"], 0)

    def test_somme_des_periodes_controlee(self):
        f = fichier_gc7([(self.code, "x", self.budget, [100, 50], 999)], total=False)
        r = importer_gc7(f, programme=self.prog)
        self.assertTrue(r["erreurs"])
        self.assertFalse(LigneBudgetaire.objects.exists())

    def test_rattachement_autre_lettre_meme_budget(self):
        autre = ("N" if self.code[0] == "H" else "H") + self.code[1:]
        f = fichier_gc7([(autre, "x", self.budget, [10, 0], 10)], total=False)
        r = importer_gc7(f, programme=self.prog)
        self.assertEqual(LigneBudgetaire.objects.get(code=autre).activite, self.activite)
        self.assertEqual(len(r["rattachements"]), 1)

    def test_pas_de_rattachement_si_budget_different(self):
        autre = ("N" if self.code[0] == "H" else "H") + self.code[1:]
        f = fichier_gc7([(autre, "x", self.budget + 500, [10, 0], 10)], total=False)
        importer_gc7(f, programme=self.prog)
        self.assertIsNone(LigneBudgetaire.objects.get(code=autre).activite)

    def test_correction_manuelle_puis_reimport(self):
        self.importer()
        ligne = LigneBudgetaire.objects.get(code=self.code)
        a1, a2 = Periode.objects.order_by("date_debut")
        services.enregistrer_ligne(self.resp, ligne, {a1: Decimal("120"), a2: Decimal("50")}, "", "")
        r = Realisation.objects.get(ligne=ligne, periode=a1)
        self.assertEqual((r.montant, r.source, r.saisi_par), (Decimal("120"), "saisie", self.resp))
        rapport = self.importer()
        self.assertEqual(len(rapport["corrections_remplacees"]), 1)
        r.refresh_from_db()
        self.assertEqual((r.montant, r.source), (Decimal("100"), "import"))

    def test_nouvelle_periode_creee(self):
        self.importer()
        f = fichier_gc7([(self.code, "x", self.budget, [100, 50, 30], 180)],
                        periodes=("Réalisations A1\nJuillet au déc 2024", "Réalisations A2\nJan au déc 2025",
                                  "Réalisations A3\nJan au JUIN 2026"), total=False)
        r = importer_gc7(f, programme=self.prog)
        self.assertEqual(r["periodes_creees"], ["A3"])

    def test_droits_et_explication(self):
        self.importer(montants=(1, 1))
        ligne = LigneBudgetaire.objects.get(code=self.code)
        if abs(services.ecart(ligne)) <= services.SEUIL_ECART:
            self.activite.realisation_cumulee += 100
            self.activite.save()
            ligne.refresh_from_db()
        self.assertTrue(services.a_expliquer(ligne))
        with self.assertRaises(PermissionDenied):
            services.enregistrer_ligne(self.agmo, ligne, {}, "", "x")
        services.enregistrer_ligne(self.resp, ligne, {}, "", "Dépenses de juillet pas encore comptabilisées")
        ligne.refresh_from_db()
        self.assertFalse(services.a_expliquer(ligne))

    def test_ecrans(self):
        self.importer()
        ligne = LigneBudgetaire.objects.get(code=self.code)
        self.client.force_login(self.agmo)
        self.assertEqual(self.client.get(reverse("budget")).status_code, 200)
        r = self.client.get(reverse("budget_ligne", args=[ligne.pk]))
        self.assertFalse(r.context["modifiable"])
        self.assertEqual(self.client.get(reverse("budget_import")).status_code, 403)
        self.client.force_login(self.resp)
        a1, a2 = Periode.objects.order_by("date_debut")
        r = self.client.post(reverse("budget_ligne", args=[ligne.pk]),
                             {f"p{a1.pk}": "110", f"p{a2.pk}": "50", "explication_ecart_cumul": "ok"}, follow=True)
        self.assertContains(r, "1 montant corrigé à la main")
        r = self.client.get(reverse("fiche_activite", args=[self.code]))
        self.assertContains(r, "Comptabilité GC7")

    def test_import_par_l_ecran(self):
        self.client.force_login(self.admin)
        f = fichier_gc7([(self.code, "x", self.budget, [5, 5], 10)], total=False)
        with open(f, "rb") as fh:
            r = self.client.post(reverse("budget_import"), {"fichier": fh})
        from imports import taches
        from imports.models import Import, TacheFond
        controle = TacheFond.objects.get(type=TacheFond.CONTROLE_GC7)
        self.assertRedirects(r, reverse("tache", args=[controle.pk]))
        self.assertContains(self.client.get(reverse("budget_import")), "fichier GC7", html=False)
        self.assertFalse(LigneBudgetaire.objects.exists())
        taches.executer(controle)
        self.assertContains(self.client.get(r.url), "Confirmer l'import")
        self.assertFalse(LigneBudgetaire.objects.exists())
        fichier_temporaire = Path(controle.parametres["chemin"])
        self.assertTrue(fichier_temporaire.exists())
        url = reverse("tache_confirmer", args=[controle.pk])
        r = self.client.post(url)
        self.client.post(url)
        suite = TacheFond.objects.get(type=TacheFond.IMPORT_GC7)
        self.assertRedirects(r, reverse("tache", args=[suite.pk]))
        self.assertFalse(LigneBudgetaire.objects.exists())
        taches.executer(suite)
        self.assertContains(self.client.get(r.url), "Voir le budget GC7")
        self.assertEqual(LigneBudgetaire.objects.count(), 1)
        self.assertEqual(Import.objects.get(type="gc7").nom_fichier, Path(f).name)
        self.assertFalse(fichier_temporaire.exists())

    def test_controle_gc7_en_echec_non_confirmable(self):
        from imports import taches
        from imports.models import TacheFond
        self.client.force_login(self.admin)
        t = taches.creer(TacheFond.CONTROLE_GC7, self.admin, programme=self.activite.programme_id,
                         nom="absent.xls", chemin="/absent/gc7.xls")
        taches.executer(t)
        self.assertEqual(t.etat, TacheFond.ECHEC)
        page = self.client.get(reverse("tache", args=[t.pk]))
        self.assertNotContains(page, "Contrôle réussi")
        self.assertNotContains(page, "Confirmer l'import")
        self.client.post(reverse("tache_confirmer", args=[t.pk]))
        self.assertFalse(TacheFond.objects.filter(type=TacheFond.IMPORT_GC7).exists())

    def test_rattachement_manuel_unique(self):
        self.importer()
        vide = LigneBudgetaire.objects.get(code="N999")
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            services.rattacher(self.admin, vide, self.activite)


@skipUnless(FICHIER_GC7.exists() and FICHIER_PS.exists(), "Fichiers de recette absents")
class RecetteGC7Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        importer_listes_taches(FICHIER_PS)
        importer_plan_suivi(FICHIER_PS, aujourd_hui=date(2026, 12, 10))
        cls.rapport = importer_gc7(FICHIER_GC7)

    def test_chiffres_du_fichier(self):
        r = self.rapport
        self.assertEqual(r["erreurs"], [])
        self.assertEqual((r["lignes"], r["periodes"]), (233, ["A1", "A2", "A3"]))
        self.assertEqual(Decimal(r["total_cumul"]), Decimal("1639782.33"))
        self.assertEqual(r["activites_sans_ligne"], [])
        self.assertEqual(r["sans_activite"], [])
        self.assertEqual(len(r["avertissements"]), 3)  # nombres dans les colonnes d'explication
        self.assertEqual(LigneBudgetaire.objects.get(code="N225").activite.code_tom2pro, "H225")

    def test_totaux_par_periode_et_ecart(self):
        periodes = list(Periode.objects.order_by("date_debut"))
        s = services.synthese(LigneBudgetaire.objects.prefetch_related("realisations").select_related("activite"), periodes)
        self.assertEqual([m for _, m in s["par_periode"]],
                         [Decimal("231946.33"), Decimal("958567.44"), Decimal("449268.56")])
        self.assertEqual(s["cumul_eme"], Decimal("2658087.19"))
        self.assertEqual(s["ecart"], Decimal("1018304.86"))
        self.assertEqual(s["nb_ecarts"], 32)  # au-delà de 1 USD

    def test_reimport_sans_changement(self):
        r = importer_gc7(FICHIER_GC7)
        self.assertEqual((r["lignes_creees"], r["montants_modifies"], r["periodes_creees"]), (0, 0, []))
