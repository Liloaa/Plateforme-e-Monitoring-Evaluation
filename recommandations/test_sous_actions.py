"""V2 : sous-actions des recommandations."""
from datetime import date

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse

from alertes.services import contenu_pour
from comptes.models import Utilisateur
from recommandations import services
from recommandations.models import Axe, Evaluation, Recommandation, SousAction
from referentiels.models import Entite, Programme, Responsable


class SousActionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        prog = Programme.objects.create(code="P", libelle="P", date_debut=date(2024, 7, 1), date_fin=date(2026, 12, 31))
        axe = Axe.objects.create(evaluation=Evaluation.objects.create(programme=prog, titre="Éval"), libelle="Axe 1")
        cls.cp, cls.autre_r = Responsable.objects.create(code="CP"), Responsable.objects.create(code="SE")
        cls.ent = Entite.objects.create(sigle="DLMT")
        cls.reco = Recommandation.objects.create(axe=axe, numero=1, sous_theme="Stock", lead=cls.cp)
        cls.reco.entites_liees.add(cls.ent)
        mk = lambda u, **kw: Utilisateur.objects.create_user(u, f"{u}@x.mg", "motdepasse123", doit_changer_mdp=False, **kw)
        cls.lead = mk("lead", est_responsable_ucp=True, responsable=cls.cp)
        cls.agmo = mk("agmo", est_agmo=True, entite=cls.ent)

    def test_seul_le_lead_cree_et_le_porteur_avance(self):
        sa = SousAction(libelle="Former les magasiniers", entite=self.ent, date_prevue=date(2026, 3, 1))
        with self.assertRaises(PermissionDenied):
            services.enregistrer_sous_action(self.agmo, self.reco, sa)
        services.enregistrer_sous_action(self.lead, self.reco, sa)
        self.assertEqual(sa.ordre, 1)
        services.avancer_sous_action(self.agmo, sa, "Réalisé", "Formation faite", aujourd_hui=date(2026, 3, 5))
        sa.refresh_from_db()
        self.assertEqual((sa.statut, sa.date_realisation), ("Réalisé", date(2026, 3, 5)))
        self.assertEqual(self.reco.avancement(), (1, 1))
        dernier = self.reco.suivis.order_by("-pk").first()
        self.assertIn("Non démarré → Réalisé (1/1 réalisées). Formation faite", dernier.commentaire)

    def test_porteur_d_une_autre_entite_refuse(self):
        sa = services.enregistrer_sous_action(self.lead, self.reco,
                                              SousAction(libelle="Audit", responsable=self.autre_r))
        with self.assertRaises(PermissionDenied):
            services.avancer_sous_action(self.agmo, sa, "En cours")

    def test_retard_dans_l_alerte_et_ecrans(self):
        services.enregistrer_sous_action(self.lead, self.reco, SousAction(
            libelle="Inventaire", entite=self.ent, date_prevue=date(2026, 1, 10)))
        textes = [t for titre, items in contenu_pour(self.agmo, date(2026, 2, 1)) for t, _ in items
                  if titre.startswith("Sous-actions")]
        self.assertEqual(len(textes), 1)
        self.assertIn("1.1 Inventaire", textes[0])
        self.client.force_login(self.agmo)
        r = self.client.get(reverse("recommandation", args=[self.reco.pk]))
        self.assertContains(r, "Inventaire")
        self.assertContains(r, "Mettre à jour")          # le porteur peut avancer
        self.assertNotContains(r, "Ajouter une sous-action")
        self.assertContains(self.client.get(reverse("recommandations")), "0/1")
        self.assertEqual(self.client.get(reverse("sous_action_nouvelle", args=[self.reco.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("export_recommandations")).status_code, 200)
