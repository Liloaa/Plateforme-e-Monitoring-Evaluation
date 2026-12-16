"""Cahier des charges, ch. 10 : frise chronologique des recommandations et mise à jour sans rechargement."""
from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse

from comptes.models import Utilisateur
from recommandations.frise import COULEURS, frise
from recommandations.models import Axe, Evaluation, Recommandation
from referentiels.choix import Urgence
from referentiels.models import Programme, Responsable

AUJ = date.today()  # la liste calcule l'urgence au jour même


class FriseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        prog = Programme.objects.create(code="P", libelle="P", date_debut=date(2024, 7, 1), date_fin=date(2027, 12, 31))
        ev = Evaluation.objects.create(programme=prog, titre="Éval")
        cls.a1, cls.a2 = Axe.objects.create(evaluation=ev, libelle="Axe A"), Axe.objects.create(evaluation=ev, libelle="Axe B")
        cp = Responsable.objects.create(code="CP")
        mk = lambda axe, n, d, **kw: Recommandation.objects.create(axe=axe, numero=n, sous_theme=f"R{n}", lead=cp, date_indicative=d, **kw)
        cls.retard = mk(cls.a1, 1, AUJ - timedelta(days=20))
        cls.meme_jour = mk(cls.a1, 2, AUJ - timedelta(days=20))
        cls.urgent = mk(cls.a2, 3, AUJ + timedelta(days=10))
        cls.realisee = mk(cls.a2, 4, AUJ - timedelta(days=60), statut="Réalisé", date_cloture=AUJ - timedelta(days=5))
        cls.sans_date = mk(cls.a2, 5, None)
        cls.admin = Utilisateur.objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True, doit_changer_mdp=False)

    def test_frise(self):
        f = frise(Recommandation.objects.all(), lambda pk: f"/r/{pk}/", AUJ)
        self.assertEqual([l["axe"] for l in f["lignes"]], ["Axe A", "Axe B"])
        a, b = f["lignes"]
        # Deux recommandations le même jour : empilées sur deux niveaux, la ligne s'agrandit.
        self.assertEqual([(r["numero"], r["niveau"]) for r in a["ronds"]], [(1, 0), (2, 1)])
        self.assertEqual(a["ronds"][0]["x"], a["ronds"][1]["x"])
        self.assertGreater(a["hauteur"], b["hauteur"] - 1)
        couleurs = {r["numero"]: r["fond"] for r in b["ronds"]}
        self.assertEqual(couleurs[3], COULEURS[Urgence.URGENT][0])
        self.assertEqual(a["ronds"][0]["fond"], COULEURS[Urgence.EN_RETARD][0])
        # Réalisée : placée à sa date de clôture, en vert.
        r4 = next(r for r in b["ronds"] if r["numero"] == 4)
        self.assertGreater(r4["x"], a["ronds"][0]["x"])
        self.assertIn("réalisée", r4["bulle"])
        self.assertEqual([s["numero"] for s in f["sans_date"]], [5])
        self.assertEqual(r4["lien"], f"/r/{self.realisee.pk}/")
        self.assertIsNone(frise([self.sans_date], str, AUJ))

    def test_page_filtree_et_zones(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("recommandations"), {"urgence": "En retard"})
        html = r.content.decode()
        self.assertContains(r, "<title>Recommandations")
        self.assertNotIn("<script", html.split("<title>")[1].split("</title>")[0])  # plus de script dans le titre
        for zone in ("zone-exports", "zone-synthese", "zone-liste"):
            self.assertIn(f'id="{zone}" data-ajax-zone', html)
        self.assertContains(r, 'id="donnees-repartitions"')
        self.assertContains(r, "navigation_ajax.js")
        self.assertContains(r, "Frise chronologique")
        # Chiffres et frise suivent les filtres.
        self.assertEqual(r.context["s"]["total"], 2)
        self.assertEqual(r.context["total_general"], 5)
        self.assertEqual(sum(l["nb"] for l in r.context["frise"]["lignes"]), 2)

    def test_rma_zone(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse("rma"))
        self.assertContains(r, 'id="zone-rma" data-ajax-zone')
        self.assertContains(r, 'id="donnees-carte"')
        self.assertContains(r, "data-ajax")
