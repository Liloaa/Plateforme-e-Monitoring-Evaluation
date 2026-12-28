"""UC03 (gestion des activités) et suivi financier (réalisation cumulée et engagement)."""
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from referentiels.choix import EtatSaisie, StatutActivite

from . import services
from .models import Activite, Saisie
from .tests import BaseActivite


class Comptes(BaseActivite):
    def setUp(self):
        super().setUp()
        from comptes.models import Utilisateur
        self.admin = Utilisateur.objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True,
                                                     doit_changer_mdp=False)


class FinancierTests(Comptes):
    """Décision UCP du 28/12/2026 : forecast clôture = budget restant − engagement (saisi par l'admin)."""

    def test_forecast_calcule_avec_l_engagement(self):
        services.enregistrer_financier(self.admin, self.activite, {"realisation_cumulee": None,
                                                                   "engagement": Decimal("150")})
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.engagement, Decimal("150"))
        self.assertEqual(self.activite.forecast_effectif(), Decimal("250"))  # 400 restant − 150
        self.assertEqual(self.activite.realisation_previsionnelle(), Decimal("850"))
        self.assertEqual(Saisie.objects.get(champ="engagement").etat, EtatSaisie.VALIDEE)

    def test_engagement_superieur_au_restant_bloque(self):
        with self.assertRaises(ValidationError) as e:
            services.enregistrer_financier(self.admin, self.activite, {"realisation_cumulee": None,
                                                                       "engagement": Decimal("401")})
        self.assertIn("dépasse le budget restant", str(e.exception))
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.engagement, Decimal("0"))

    def test_realisation_qui_rend_le_forecast_negatif_bloquee(self):
        services.enregistrer_financier(self.admin, self.activite, {"realisation_cumulee": None,
                                                                   "engagement": Decimal("300")})
        with self.assertRaises(ValidationError):
            services.enregistrer_financier(self.resp, self.activite, {"realisation_cumulee": Decimal("800")})

    def test_engagement_reserve_a_l_admin(self):
        for user in (self.resp, self.agmo):
            with self.assertRaises(ValidationError):
                services.enregistrer_financier(user, self.activite, {"realisation_cumulee": None,
                                                                     "engagement": Decimal("10")})

    def test_budget_reduit_sous_l_engagement_refuse(self):
        from .forms import ActiviteForm
        services.enregistrer_financier(self.admin, self.activite, {"realisation_cumulee": None,
                                                                   "engagement": Decimal("300")})
        self.activite.refresh_from_db()
        a = self.activite
        donnees = {"programme": a.programme_id, "code_tom2pro": a.code_tom2pro, "code_activite": a.code_activite,
                   "intitule": a.intitule, "intervention": a.intervention_id, "element_cout": a.element_cout_id,
                   "type": a.type_id, "responsable_pr": a.responsable_pr_id, "entite_agmo": a.entite_agmo_id,
                   "entite_sr": "", "budget_pluriannuel": "800", "indicateur_processus": "x", "cible": "10"}
        form = ActiviteForm(donnees, instance=a)
        self.assertFalse(form.is_valid())
        self.assertIn("budget_pluriannuel", form.errors)

    def test_agmo_ne_peut_pas_changer_la_realisation(self):
        with self.assertRaises(ValidationError):
            services.enregistrer_financier(self.agmo, self.activite, {
                "realisation_cumulee": self.activite.realisation_cumulee + 1})

    def test_responsable_saisit_la_realisation_validee(self):
        services.enregistrer_financier(self.resp, self.activite, {"realisation_cumulee": Decimal("500")})
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.realisation_cumulee, Decimal("500"))
        self.assertEqual(Saisie.objects.get(champ="realisation_cumulee").etat, EtatSaisie.VALIDEE)

    def test_montant_negatif_refuse(self):
        with self.assertRaises(ValidationError):
            services.enregistrer_financier(self.resp, self.activite, {"realisation_cumulee": Decimal("-1")})

    def test_ecran_fiche_admin(self):
        self.client.force_login(self.admin)
        url = reverse("fiche_activite", args=[self.activite.code_tom2pro])
        r = self.client.post(url, {"action": "financier", "realisation_cumulee": "600", "engagement": "500"},
                             follow=True)
        self.assertContains(r, "dépasse le budget restant")
        r = self.client.post(url, {"action": "financier", "realisation_cumulee": "600", "engagement": "100"},
                             follow=True)
        self.assertContains(r, "Suivi financier enregistré")
        self.assertContains(r, "Forecast clôture")
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.engagement, Decimal("100"))

    def test_ecran_fiche_agmo_en_lecture(self):
        self.client.force_login(self.agmo)
        url = reverse("fiche_activite", args=[self.activite.code_tom2pro])
        r = self.client.get(url)
        self.assertContains(r, "Saisi par l'administrateur")
        self.assertNotContains(r, "Enregistrer le suivi financier")
        self.client.post(url, {"action": "financier", "engagement": "100"})
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.engagement, Decimal("0"))


class GestionTests(Comptes):
    def test_retour_de_fiche_conserve_la_recherche_apres_enregistrement(self):
        self.client.force_login(self.admin)
        code = self.activite.code_tom2pro
        liste = reverse("gestion_activites", query={"q": code})
        fiche = reverse("fiche_activite", args=[code], query={"q": code, "origine": "gestion_activites"})
        self.assertContains(self.client.get(liste), f'href="{fiche.replace("&", "&amp;")}"')

        reponse = self.client.post(fiche, {"action": "financier", "engagement": "100"}, follow=True)
        self.assertEqual(reponse.redirect_chain, [(fiche, 302)])
        self.assertContains(reponse, f'href="{liste}">← Gestion des activités</a>')

    def donnees(self, **kw):
        a = self.activite
        d = {"programme": a.programme_id, "code_tom2pro": "N900", "code_activite": "900",
             "intitule": "Nouvelle formation", "intervention": a.intervention_id, "element_cout": a.element_cout_id,
             "type": a.type_id, "responsable_pr": a.responsable_pr_id, "entite_agmo": a.entite_agmo_id,
             "entite_sr": "", "budget_pluriannuel": "1000", "indicateur_processus": "Nombre formés", "cible": "20"}
        d.update(kw)
        return d

    def test_creation_genere_les_taches(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("nouvelle_activite"), self.donnees())
        n = Activite.objects.get(code_tom2pro="N900")
        self.assertRedirects(r, reverse("fiche_activite", args=["N900"]))
        self.assertEqual(n.taches.count(), self.activite.type.etapes.count())
        self.assertEqual(n.statut, StatutActivite.NON_DEMARREE)
        self.assertEqual(n.cible_initiale, Decimal("20"))

    def test_code_invalide_ou_en_double(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse("nouvelle_activite"), self.donnees(code_tom2pro="X12"))
        self.assertContains(r, "Format attendu")
        r = self.client.post(reverse("nouvelle_activite"), self.donnees(code_tom2pro=self.activite.code_tom2pro))
        self.assertContains(r, "existe déjà")

    def test_reserve_a_l_admin(self):
        self.client.force_login(self.resp)
        self.assertEqual(self.client.get(reverse("gestion_activites")).status_code, 403)
        self.assertEqual(self.client.get(reverse("nouvelle_activite")).status_code, 403)

    def test_type_bloque_si_dates(self):
        t = self.activite.taches.first()
        t.date_prevue = "2026-01-10"
        t.save()
        from referentiels.models import EtapeReference, TypeActivite
        autre = TypeActivite.objects.create(code="S", libelle="Supervision")
        EtapeReference.objects.create(type=autre, ordre=1, libelle="Seule étape", statut_associe="Terminée")
        with self.assertRaises(ValidationError):
            ancien = self.activite.type_id
            self.activite.type = autre
            services.modifier_activite(self.admin, self.activite, ancien)

    def test_archiver_puis_restaurer(self):
        self.client.force_login(self.admin)
        code = self.activite.code_tom2pro
        self.client.post(reverse("archiver_activite", args=[code]))
        self.assertFalse(services.activites_visibles(self.admin).filter(pk=self.activite.pk).exists())
        self.client.post(reverse("archiver_activite", args=[code]), {"restaurer": "1"})
        self.assertTrue(services.activites_visibles(self.admin).filter(pk=self.activite.pk).exists())

    def test_suppression_seulement_si_vierge(self):
        services.enregistrer_financier(self.admin, self.activite, {"realisation_cumulee": Decimal("10")})
        with self.assertRaises(ValidationError):
            services.supprimer(self.admin, self.activite)
        self.client.force_login(self.admin)
        self.client.post(reverse("nouvelle_activite"), self.donnees())
        self.client.post(reverse("supprimer_activite", args=["N900"]))
        self.assertFalse(Activite.objects.filter(code_tom2pro="N900").exists())

    def test_agmo_ne_peut_pas_creer(self):
        with self.assertRaises(PermissionDenied):
            services.creer_activite(self.agmo, Activite())

    def test_changer_le_type_sans_dates_remplace_les_etapes(self):
        from referentiels.models import EtapeReference, TypeActivite
        autre = TypeActivite.objects.create(code="S", libelle="Supervision")
        EtapeReference.objects.create(type=autre, ordre=1, libelle="Seule étape", statut_associe="Terminée")
        ancien = self.activite.type_id
        self.activite.type = autre
        services.modifier_activite(self.admin, self.activite, ancien)
        self.assertEqual(self.activite.taches.count(), 1)
