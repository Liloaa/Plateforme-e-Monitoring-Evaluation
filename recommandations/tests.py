"""RG14 : urgence d'une recommandation."""
from datetime import date

from django.test import SimpleTestCase

from referentiels.choix import StatutRecommandation, Urgence

from .models import Recommandation

J = date(2026, 12, 10)


class UrgenceTests(SimpleTestCase):
    def reco(self, d, statut=StatutRecommandation.NON_DEMARRE):
        return Recommandation(date_indicative=d, statut=statut)

    def test_categories(self):
        self.assertEqual(self.reco(None).urgence(J), Urgence.CONTINU)
        self.assertEqual(self.reco(date(2026, 9, 30)).urgence(J), Urgence.EN_RETARD)
        self.assertEqual(self.reco(date(2026, 12, 31)).urgence(J), Urgence.URGENT)
        self.assertEqual(self.reco(date(2027, 1, 31)).urgence(J), Urgence.A_VENIR)

    def test_realisee_sans_urgence(self):
        # Corrige le défaut d'Excel : « Réalisé » + « En retard ».
        self.assertIsNone(self.reco(date(2026, 9, 30), StatutRecommandation.REALISE).urgence(J))

    def test_jours_restants(self):
        self.assertEqual(self.reco(date(2026, 12, 15)).jours_restants(J), 5)


# --- UC13 à UC15 : périmètre, suivi, clôture par le Lead, import --------------------------

from pathlib import Path
from unittest import skipUnless

from django.conf import settings as djsettings
from django.core import mail
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from comptes.models import Utilisateur
from referentiels.models import Entite, Programme, Responsable

from . import services
from .models import Axe, Evaluation, Recommandation, SuiviRecommandation

DOSSIER_RECETTE = Path(djsettings.BASE_DIR) / "donnees_test"
FICHIER_RECO = DOSSIER_RECETTE / "Tableau-suivi-recommandations-CS8.xlsx"
if not FICHIER_RECO.exists():
    FICHIER_RECO = DOSSIER_RECETTE / "Tableau_de_suivi_recommandations_UCP_CS8.xlsx"


class BaseReco(TestCase):
    @classmethod
    def setUpTestData(cls):
        prog = Programme.objects.create(code="P", libelle="P", date_debut=date(2024, 1, 1), date_fin=date(2026, 12, 31))
        ev = Evaluation.objects.create(programme=prog, titre="Éval CS8")
        cls.axe = Axe.objects.create(evaluation=ev, libelle="Passation des marchés")
        cls.gp = Responsable.objects.create(code="GP")
        cls.rf = Responsable.objects.create(code="RF")
        cls.dsb = Entite.objects.create(sigle="DGFS/DSSB")
        cls.autre_entite = Entite.objects.create(sigle="UCP")
        cls.reco = Recommandation.objects.create(axe=cls.axe, numero=7, sous_theme="Réformes", lead=cls.gp,
                                                 date_indicative=date(2026, 9, 30))
        cls.reco.entites_liees.add(cls.dsb)
        cls.reco.responsables_lies.add(cls.rf)
        u = Utilisateur.objects.create_user
        cls.lead = u("lead", "lead@x.mg", "motdepasse123", responsable=cls.gp, est_responsable_ucp=True, doit_changer_mdp=False)
        cls.rf_user = u("rf", "rf@x.mg", "motdepasse123", responsable=cls.rf, est_responsable_ucp=True, doit_changer_mdp=False)
        cls.agmo = u("agmo", "agmo@x.mg", "motdepasse123", est_agmo=True, entite=cls.dsb, doit_changer_mdp=False)
        cls.etranger = u("etr", "etr@x.mg", "motdepasse123", est_agmo=True, entite=cls.autre_entite, doit_changer_mdp=False)
        cls.admin = u("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True, doit_changer_mdp=False)


class PerimetreTests(BaseReco):
    def test_filtre_responsables_et_export_sur_le_meme_perimetre(self):
        from exports.tests import ouvrir

        autre = Recommandation.objects.create(axe=self.axe, numero=8, lead=self.gp, sous_theme="Hors filtre")
        autre.responsables_lies.add(self.gp)
        self.reco.responsables_lies.add(self.gp)
        self.client.force_login(self.admin)
        params = {"responsable": [self.rf.code, "INCONNU"]}
        liste = self.client.get(reverse("recommandations"), params)
        self.assertEqual([l["r"] for l in liste.context["lignes"]], [self.reco])
        classeur = ouvrir(self.client.get(reverse("export_recommandations"), params))
        feuille = classeur["Tableau de suivi"]
        self.assertIn("Responsables liés : RF, INCONNU", feuille["A2"].value)
        self.assertEqual([r[0] for r in feuille.iter_rows(min_row=6, values_only=True)], [7])

        liste = self.client.get(reverse("recommandations"), {"responsable": [self.rf.code, self.gp.code]})
        self.assertEqual([l["r"].numero for l in liste.context["lignes"]], [7, 8])

    def test_qui_voit(self):
        for user in (self.lead, self.rf_user, self.agmo, self.admin):
            self.assertTrue(services.peut_voir(user, self.reco), user)
        self.assertFalse(services.peut_voir(self.etranger, self.reco))

    def test_ecran_interdit_hors_perimetre(self):
        self.client.force_login(self.etranger)
        self.assertEqual(self.client.get(reverse("recommandation", args=[self.reco.pk])).status_code, 403)
        r = self.client.get(reverse("recommandations"))
        self.assertEqual(len(r.context["lignes"]), 0)


class SuiviTests(BaseReco):
    def test_commentaire_obligatoire(self):
        with self.assertRaises(ValidationError):
            services.ajouter_suivi(self.agmo, self.reco, "  ")

    def test_agmo_commente_mais_ne_change_pas_le_statut(self):
        services.ajouter_suivi(self.agmo, self.reco, "Réunion tenue")
        with self.assertRaises(PermissionDenied):
            services.ajouter_suivi(self.agmo, self.reco, "Fini", statut="En cours")

    def test_seul_le_lead_declare_realise(self):
        with self.assertRaises(ValidationError):
            services.ajouter_suivi(self.admin, self.reco, "OK", statut="Réalisé")
        services.ajouter_suivi(self.lead, self.reco, "Manuel adopté", statut="Réalisé", aujourd_hui=J)
        self.reco.refresh_from_db()
        self.assertEqual((self.reco.statut, self.reco.date_cloture), ("Réalisé", J))
        self.assertIsNone(self.reco.urgence(J))

    def test_admin_change_les_autres_statuts(self):
        services.ajouter_suivi(self.admin, self.reco, "Démarré", statut="En cours")
        self.reco.refresh_from_db()
        self.assertEqual(self.reco.statut, "En cours")

    def test_proposition_de_cloture_puis_decision(self):
        services.ajouter_suivi(self.agmo, self.reco, "Tout est fait", proposer_cloture=True)
        self.assertIsNotNone(services.cloture_proposee(self.reco))
        self.assertEqual(services.a_cloturer(self.lead), [self.reco])
        self.assertEqual(mail.outbox[0].to, ["lead@x.mg"])
        # Le Lead refuse : il répond avec un autre statut -> la proposition est traitée.
        services.ajouter_suivi(self.lead, self.reco, "Il manque la signature", statut="En cours")
        self.assertIsNone(services.cloture_proposee(self.reco))

    def test_lead_cloture_la_proposition(self):
        services.ajouter_suivi(self.rf_user, self.reco, "Fait", proposer_cloture=True)
        self.client.force_login(self.lead)
        r = self.client.post(reverse("recommandation", args=[self.reco.pk]),
                             {"commentaire": "Validé", "statut": "Réalisé"}, follow=True)
        self.assertContains(r, "Statut : Réalisé")
        self.assertEqual(services.a_cloturer(self.lead), [])

    def test_formulaire_agmo_sans_statut(self):
        self.client.force_login(self.agmo)
        r = self.client.get(reverse("recommandation", args=[self.reco.pk]))
        self.assertNotIn("statut", r.context["form"].fields)
        self.assertIn("proposer_cloture", r.context["form"].fields)

    def test_synthese(self):
        s = services.synthese([self.reco], J)
        self.assertEqual((s["total"], s["en_retard"]), (1, 1))


class GestionRecoTests(BaseReco):
    def donnees(self, **kw):
        d = {"evaluation": self.axe.evaluation_id, "axe_existant": self.axe.pk, "nouvel_axe": "", "numero": 8,
             "sous_theme": "Nouveau", "constat": "", "recommandations": "Faire", "texte_responsables": "UCP",
             "echeance_texte": "Janvier 2027", "date_indicative": "2027-01-31", "lead": self.rf.pk,
             "entites_liees": [self.dsb.pk]}
        d.update(kw)
        return d

    def test_creer_avec_nouvel_axe(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("recommandation_nouvelle"), self.donnees(axe_existant="", nouvel_axe="Sauvegarde"))
        r = Recommandation.objects.get(numero=8)
        self.assertEqual(r.axe.libelle, "Sauvegarde")
        self.assertEqual(list(r.entites_liees.all()), [self.dsb])

    def test_numero_en_double(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("recommandation_nouvelle"), self.donnees(numero=7))
        self.assertContains(r, "existe déjà")

    def test_reserve_admin(self):
        self.client.force_login(self.lead)
        self.assertEqual(self.client.get(reverse("recommandation_nouvelle")).status_code, 403)


@skipUnless(FICHIER_RECO.exists(), "Fichier de recette absent")
class ImportRecoTests(TestCase):
    def test_reprise_comme_excel(self):
        from imports.services import importer_recommandations
        Programme.objects.create(code="SRPS-CS7", libelle="x", date_debut=date(2024, 7, 1), date_fin=date(2026, 12, 31))
        rapport = importer_recommandations(FICHIER_RECO)
        self.assertEqual(rapport["erreurs"], [])
        self.assertEqual(Recommandation.objects.count(), 36)
        s = services.synthese(Recommandation.objects.all(), J)
        self.assertEqual({c: n for c, _, n in s["par_statut"]},
                         {"Non démarré": 30, "En cours": 3, "Réalisé": 3, "En retard": 0, "Reporté": 0})
        self.assertEqual(dict(s["par_axe"])["Outils et systèmes d'information"], 8)
        self.assertEqual(SuiviRecommandation.objects.count(), 9)
        self.assertIn("•", Recommandation.objects.get(numero=2).recommandations)
        self.assertIn("\n", Recommandation.objects.get(numero=2).recommandations)
        # Ré-import : pas de doublon.
        importer_recommandations(FICHIER_RECO)
        self.assertEqual((Recommandation.objects.count(), SuiviRecommandation.objects.count()), (36, 9))
