"""V2 : descente de la carte RMA jusqu'aux communes, puis aux fokontany et formations sanitaires."""
from django.test import TestCase
from django.urls import reverse

from comptes.models import Utilisateur
from rma import services
from rma.models import RapportRMA, ZoneAdmin


class DescenteRMATests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mg = ZoneAdmin.objects.create(pcode="MG", niveau=0, nom="Madagascar")
        r = ZoneAdmin.objects.create(pcode="MG11", niveau=1, nom="Analamanga", parent=mg)
        cls.d = ZoneAdmin.objects.create(pcode="MG11101", niveau=2, nom="Tana I", parent=r, x=47.5, y=-18.9)
        cls.c1 = ZoneAdmin.objects.create(pcode="MG11101001", niveau=3, nom="Commune A", parent=cls.d, x=47.51, y=-18.91)
        cls.c2 = ZoneAdmin.objects.create(pcode="MG11101002", niveau=3, nom="Commune B", parent=cls.d, x=47.52, y=-18.92)
        mk = lambda uid, nom, zone, commune, att, rec, tps: RapportRMA.objects.create(
            niveau="communautaire", uid_source=uid, nom_structure=nom, commune=commune, periode="202601",
            district=cls.d, zone=zone, attendu=att, recu=rec, a_temps=tps)
        mk("F1", "Fkt 1", cls.c1, "Commune A", 1, 1, 1)
        mk("F2", "Fkt 2", cls.c1, "Commune A", 1, 0, 0)
        mk("F3", "Fkt 3", None, "Kominina X", 1, 1, 0)
        cls.u = Utilisateur.objects.create_user("lecteur", "l@x.mg", "motdepasse123", doit_changer_mdp=False, est_admin_eme=True)

    def test_par_commune_et_non_reconnues(self):
        lignes = {l["nom"]: l for l in services.par_commune(services.filtrer({}), "MG11101")}
        self.assertEqual((lignes["Commune A"]["attendu"], lignes["Commune A"]["recu"]), (2, 1))
        self.assertTrue(lignes["Commune B"]["vide"])
        self.assertEqual(lignes["Communes non reconnues"]["noms"], ["Kominina X"])

    def test_structures_d_une_commune(self):
        s = services.par_structure(services.filtrer({"commune": "MG11101001"}))
        self.assertEqual([x["nom"] for x in s], ["Fkt 2", "Fkt 1"])  # la plus faible complétude d'abord

    def test_ecran_et_export(self):
        from decimal import Decimal

        from exports.tests import ouvrir

        self.client.force_login(self.u)
        r = self.client.get(reverse("rma"), {"district": "MG11101", "debut": "202601", "fin": "202601"})
        self.assertContains(r, "Complétude par commune")
        self.assertContains(r, "Analamanga")  # région déduite du district
        self.assertContains(r, "Rapports attendus, reçus et non reçus par mois")
        self.assertEqual(r.context["courbe"]["attendus"], [3])
        self.assertEqual(r.context["courbe"]["recus"], [2])
        self.assertEqual(r.context["couverture"], {"communes": 2, "couvertes": 1, "taux": Decimal("0.5")})
        r = self.client.get(reverse("rma"), {"district": "MG11101", "commune": "MG11101001", "debut": "202601", "fin": "202601"})
        self.assertContains(r, "Fokontany et formations sanitaires — commune Commune A")
        self.assertContains(r, "Fkt 2")
        self.assertEqual(r.context["couverture"], {"communes": 1, "couvertes": 1, "taux": Decimal("1")})
        x = self.client.get(reverse("export_rma"), {"district": "MG11101", "commune": "MG11101001", "debut": "202601", "fin": "202601"})
        feuille = ouvrir(x)["Couverture des communes"]
        self.assertEqual([c.value for c in feuille[feuille.max_row]], [1, 1, 1])


class FokontanyGPSTests(TestCase):
    def test_position_exacte_approchee_ou_aucune(self):
        d = ZoneAdmin.objects.create(pcode="MG11101", niveau=2, nom="D")
        c = ZoneAdmin.objects.create(pcode="MG11101001", niveau=3, nom="C", parent=d)
        ZoneAdmin.objects.create(pcode="MG111010010001", niveau=4, nom="Ambohijanahary Avaratra", parent=c, x=47.1, y=-18.1)
        ZoneAdmin.objects.create(pcode="MG111010010002", niveau=4, nom="Soavikanjaka", parent=c, x=47.2, y=-18.2)
        structures = [{"nom": n, "niveau": "communautaire"} for n in ("Ambohijanahary Nord", "Soavinkanjaka", "Inconnu")]
        structures.append({"nom": "CSB2 C", "niveau": "csb"})
        res = services.positionner_fokontany(structures, "MG11101001")
        self.assertEqual([r["position"] for r in res], ["exacte", "approchée", "", ""])
        self.assertEqual((res[0]["x"], res[1]["nom_officiel"]), (47.1, "Soavikanjaka"))
        self.assertIsNone(res[2]["x"])


class ContoursOCHATests(TestCase):
    """Contours des communes et fokontany (manage.py preparer_contours, shapefile OCHA cod-ab-mdg)."""

    def test_fichiers(self):
        import json
        from pathlib import Path
        from django.conf import settings
        geo = Path(settings.BASE_DIR) / "static" / "geo"
        communes = sorted((geo / "communes").glob("*.geojson"))
        self.assertGreaterEqual(len(communes), 119)
        self.assertEqual(len(list((geo / "fokontany").glob("*.geojson"))), 1645)
        d = json.loads((geo / "communes" / "MG11103.geojson").read_text(encoding="utf-8"))
        pcodes = {f["properties"]["pcode"] for f in d["features"]}
        self.assertIn("MG11103210", pcodes)  # Ampanotokana, P-code de la base (pas MDG.001…)
        self.assertTrue(all(p.startswith("MG11103") and len(p) == 10 for p in pcodes))
        self.assertEqual(d["features"][0]["geometry"]["type"], "MultiPolygon")
        f = json.loads((geo / "fokontany" / "MG11103210.geojson").read_text(encoding="utf-8"))
        self.assertTrue(all(len(x["properties"]["pcode"]) == 13 for x in f["features"]))
