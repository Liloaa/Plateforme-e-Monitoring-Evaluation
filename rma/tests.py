"""RMA : import (RG11 région déduite du district), alias, lignes ignorées, remplacement des mois, indicateurs, écran."""
import tempfile
from decimal import Decimal
from pathlib import Path

import openpyxl
from django.test import TestCase
from django.urls import reverse

from comptes.models import Utilisateur
from imports.services import ImportRefuse, importer_rma

from . import services
from .models import AliasLieu, RapportRMA, ZoneAdmin

COMM = ["REGION", "DISTRICT", "COMMUNE", "CSB Rattachement", "UID Fokontany", "FOKONTANY", "periodcode",
        "RMA Attendu", "RMA Reçu", "RMA Prompt", "Année", "Mois"]
CSB = ["REGION", "DISTRICT", "COMMUNE", "UID_FS", "FS", "periodcode", "RMA attendu", "RMA reçu", "RMA prompt",
       "Annee", "Mois", "TYPE"]


def fichier(comm=(), csb=()):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "RMA Comm"
    ws.append(COMM)
    for r in comm:
        ws.append(list(r))
    ws2 = wb.create_sheet("RMA CSB")
    ws2.append(CSB)
    for r in csb:
        ws2.append(list(r))
    f = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    wb.save(f.name)
    return f.name


def comm(district, commune, uid, periode, a, r, t, region="Analanjirofo"):
    return [region, district, commune, "CSB2 X", uid, f"Fkt {uid}", periode, a, r, t, periode[:4], periode[4:]]


def csb(district, commune, uid, periode, a, r, t, type_="CSB"):
    return ["Analamanga", district, commune, uid, f"CSB {uid}", periode, a, r, t, periode[:4], periode[4:], type_]


class BaseRMA(TestCase):
    @classmethod
    def setUpTestData(cls):
        mg = ZoneAdmin.objects.create(pcode="MG", niveau=0, nom="Madagascar")
        cls.ambatosoa = ZoneAdmin.objects.create(pcode="MG34", niveau=1, nom="Ambatosoa", parent=mg)
        cls.analamanga = ZoneAdmin.objects.create(pcode="MG11", niveau=1, nom="Analamanga", parent=mg)
        cls.maroantsetra = ZoneAdmin.objects.create(pcode="MG34303", niveau=2, nom="Maroantsetra", parent=cls.ambatosoa)
        cls.arr1 = ZoneAdmin.objects.create(pcode="MG11118", niveau=2, nom="1er Arrondissement", parent=cls.analamanga)
        cls.ankazobe = ZoneAdmin.objects.create(pcode="MG11106", niveau=2, nom="Ankazobe", parent=cls.analamanga)
        cls.commune = ZoneAdmin.objects.create(pcode="MG34303010", niveau=3, nom="Maroantsetra", parent=cls.maroantsetra)


class ImportRMATests(BaseRMA):
    def test_region_deduite_du_district(self):
        r = importer_rma(fichier(comm=[comm("Maroantsetra", "Maroantsetra", "u1", "202601", 1, 1, 1)]))
        self.assertEqual(r["erreurs"], [])
        rap = RapportRMA.objects.get()
        self.assertEqual(rap.district.parent, self.ambatosoa)  # et non Analanjirofo (colonne REGION)
        self.assertEqual(rap.zone, self.commune)

    def test_antananarivo_renivohitra_par_arrondissement(self):
        importer_rma(fichier(csb=[csb("Antananarivo Renivohitra", "1er Arrondissement", "f1", "202601", 1, 1, 0)]))
        self.assertEqual(RapportRMA.objects.get().district, self.arr1)

    def test_district_inconnu_bloque_tout(self):
        r = importer_rma(fichier(comm=[comm("Maroantsetra", "x", "u1", "202601", 1, 1, 1),
                                       comm("Nulle-Part", "x", "u2", "202601", 1, 1, 1)]))
        self.assertIn("Nulle-Part", r["erreurs"][0]["message"])
        self.assertFalse(RapportRMA.objects.exists())

    def test_alias_de_district(self):
        AliasLieu.objects.create(nom_source="Maroantsetra Ville", niveau=2, zone=self.maroantsetra)
        r = importer_rma(fichier(comm=[comm("Maroantsetra Ville", "x", "u1", "202601", 1, 0, 0)]))
        self.assertEqual(r["erreurs"], [])
        self.assertEqual(RapportRMA.objects.get().district, self.maroantsetra)

    def test_lignes_ignorees(self):
        r = importer_rma(fichier(csb=[csb("Ankazobe", "Ankazobe", "f1", "202511", 1, "EN DOUBLE", 1),
                                      csb("Ankazobe", "Ankazobe", "f2", "202510", 1, 12, 1),
                                      csb("Ankazobe", "Ankazobe", "f3", "202510", 1, 1, 1)]))
        self.assertEqual(r["lignes_incoherentes"], 2)
        self.assertEqual(len(r["lignes_ignorees"]), 2)
        self.assertEqual(RapportRMA.objects.count(), 1)

    def test_doublon_et_periode_invalide(self):
        r = importer_rma(fichier(comm=[comm("Maroantsetra", "x", "u1", "202601", 1, 1, 1),
                                       comm("Maroantsetra", "x", "u1", "202601", 1, 1, 1),
                                       comm("Maroantsetra", "x", "u3", "2026-1", 1, 1, 1)]))
        self.assertEqual(len(r["erreurs"]), 2)

    def test_les_mois_du_fichier_remplacent_les_anciens(self):
        importer_rma(fichier(comm=[comm("Maroantsetra", "x", "u1", "202601", 1, 0, 0),
                                   comm("Maroantsetra", "x", "u1", "202602", 1, 0, 0)]))
        importer_rma(fichier(comm=[comm("Maroantsetra", "x", "u1", "202602", 1, 1, 1)]))
        self.assertEqual(RapportRMA.objects.count(), 2)
        self.assertEqual(RapportRMA.objects.get(periode="202602").recu, 1)

    def test_sans_decoupage(self):
        ZoneAdmin.objects.filter(niveau=3).delete()
        ZoneAdmin.objects.filter(niveau=2).delete()
        with self.assertRaises(ImportRefuse):
            importer_rma(fichier())


class IndicateursRMATests(BaseRMA):
    def setUp(self):
        importer_rma(fichier(
            comm=[comm("Maroantsetra", "x", f"u{i}", "202601", 1, 1 if i < 3 else 0, 1 if i < 2 else 0) for i in range(4)],
            csb=[csb("Ankazobe", "Ankazobe", "f1", "202601", 1, 1, 1, "CSB"),
                 csb("Ankazobe", "Ankazobe", "f2", "202602", 1, 0, 0, "FSBP")]))

    def test_completude_et_promptitude(self):
        t = services.total(services.filtrer({}))
        self.assertEqual((t["attendu"], t["recu"], t["a_temps"]), (6, 4, 3))
        self.assertEqual(t["completude"], Decimal(4) / 6)
        r = {x["pcode"]: x for x in services.par_region(services.filtrer({}))}
        self.assertEqual(r["MG34"]["completude"], Decimal("0.75"))
        self.assertEqual(r["MG34"]["promptitude"], Decimal("0.5"))

    def test_filtres(self):
        self.assertEqual(services.total(services.filtrer({"niveau": "csb"}))["attendu"], 2)
        self.assertEqual(services.total(services.filtrer({"type": "FSBP"}))["attendu"], 1)
        self.assertEqual(services.total(services.filtrer({"fin": "202601"}))["attendu"], 5)
        self.assertEqual(services.total(services.filtrer({"region": "MG11"}))["attendu"], 2)
        self.assertEqual([m["periode"] for m in services.par_mois(services.filtrer({}))], ["202601", "202602"])

    def test_ecran(self):
        u = Utilisateur.objects.create_user("v", "v@x.mg", "motdepasse123", est_agmo=True, doit_changer_mdp=False)
        self.client.force_login(u)
        r = self.client.get(reverse("rma"))
        self.assertContains(r, "Complétude")
        self.assertEqual(r.context["p"]["debut"], "202601")
        r = self.client.get(reverse("rma"), {"region": "MG34"})
        self.assertEqual([d["nom"] for d in r.context["districts"]], ["Maroantsetra"])


class ImportEcranRMATests(BaseRMA):
    def test_controle_puis_confirmation(self):
        from imports import taches
        from imports.models import TacheFond
        admin = Utilisateur.objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True, doit_changer_mdp=False)
        self.client.force_login(admin)
        with open(fichier(comm=[comm("Maroantsetra", "x", "u1", "202601", 1, 1, 1)]), "rb") as fh:
            r = self.client.post(reverse("rma_importer"), {"fichier": fh})
        t = TacheFond.objects.get(type=TacheFond.CONTROLE_RMA)
        fichier_temporaire = Path(t.parametres["chemin"])
        self.assertRedirects(r, reverse("tache", args=[t.pk]), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("tache", args=[t.pk])), "En attente")
        taches.traiter_file()
        self.assertFalse(RapportRMA.objects.exists())  # contrôle seulement
        self.assertTrue(fichier_temporaire.exists())
        self.assertContains(self.client.get(reverse("tache", args=[t.pk])), "Confirmer l")
        options_retour = {"origine": "taches"}
        detail = reverse("tache", args=[t.pk], query=options_retour)
        liste = reverse("taches")
        self.assertContains(self.client.get(liste), f'href="{detail}"')
        self.assertContains(self.client.get(detail), f'href="{liste}">← Tâches de fond</a>')
        confirmation = self.client.post(reverse("tache_confirmer", args=[t.pk], query=options_retour))
        taches.traiter_file()
        self.assertEqual(RapportRMA.objects.count(), 1)
        imp = TacheFond.objects.get(type=TacheFond.IMPORT_RMA)
        self.assertRedirects(confirmation, reverse("tache", args=[imp.pk], query=options_retour),
                             fetch_redirect_response=False)
        self.assertEqual(imp.etat, TacheFond.TERMINEE)
        self.assertFalse(fichier_temporaire.exists())
        self.assertContains(self.client.get(reverse("tache", args=[imp.pk])), "Import terminé")
        # Une deuxième confirmation est refusée.
        self.client.post(reverse("tache_confirmer", args=[t.pk]))
        self.assertEqual(TacheFond.objects.filter(type=TacheFond.IMPORT_RMA).count(), 1)
