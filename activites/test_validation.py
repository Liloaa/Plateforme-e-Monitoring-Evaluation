"""Tests de UC12 : valider ou renvoyer les saisies."""
from datetime import date
from decimal import Decimal

from django.core import mail
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from referentiels.choix import EtatSaisie, StatutActivite

from . import services
from .tests import AUJOURD_HUI, BaseActivite


class ValidationServiceTests(BaseActivite):
    def soumettre_date(self, ordre, d):
        services.enregistrer_realisation(self.agmo, self.tache(ordre), d, aujourd_hui=AUJOURD_HUI)
        return self.activite.saisies.get(tache__etape__ordre=ordre, champ="date_realisation")

    def test_le_responsable_voit_seulement_son_perimetre(self):
        self.soumettre_date(6, date(2026, 1, 15))
        self.assertEqual(services.saisies_a_valider(self.resp).count(), 1)
        self.assertEqual(services.saisies_a_valider(self.agmo).count(), 0)

    def test_dates_proposees_et_egalite(self):
        self.soumettre_date(4, date(2026, 1, 15))
        with self.assertRaisesMessage(ValidationError, "15/01/2026"):
            self.soumettre_date(6, date(2026, 1, 14))
        self.soumettre_date(6, date(2026, 1, 15))

    def test_chronologie_reverifiee_a_la_validation(self):
        saisie = self.soumettre_date(4, date(2026, 1, 15))
        self.dater(6, date(2026, 1, 10))
        with self.assertRaisesMessage(ValidationError, "10/01/2026"):
            services.valider(self.resp, saisie)
        self.assertIsNone(self.tache(4).date_realisation)

    def test_valider(self):
        s = self.soumettre_date(6, date(2026, 1, 15))
        services.valider(self.resp, s)
        s.refresh_from_db()
        self.assertEqual((s.etat, s.valideur), (EtatSaisie.VALIDEE, self.resp))

    def test_l_agmo_ne_peut_pas_valider(self):
        s = self.soumettre_date(6, date(2026, 1, 15))
        with self.assertRaises(PermissionDenied):
            services.valider(self.agmo, s)

    def test_valider_applique_la_proposition(self):
        """RG8 : rien ne change avant la validation ; la validation applique la valeur et recalcule le statut."""
        s = self.soumettre_date(6, date(2026, 1, 15))
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.statut, StatutActivite.NON_DEMARREE)
        self.assertIsNone(self.tache(6).date_realisation)
        services.valider(self.resp, s)
        self.activite.refresh_from_db()
        self.assertEqual(self.tache(6).date_realisation, date(2026, 1, 15))
        self.assertEqual(self.activite.statut, StatutActivite.EN_COURS)

    def test_retour_a_la_valeur_officielle_retire_la_proposition(self):
        self.soumettre_date(6, date(2026, 1, 15))
        services.enregistrer_realisation(self.agmo, self.tache(6), None, aujourd_hui=AUJOURD_HUI)
        self.assertFalse(self.activite.saisies.filter(etat=EtatSaisie.SOUMISE).exists())

    def test_renvoyer_laisse_la_valeur_officielle(self):
        s = self.soumettre_date(6, date(2026, 1, 15))
        services.renvoyer(self.resp, s, "Pas de PV de démarrage", aujourd_hui=AUJOURD_HUI)
        self.activite.refresh_from_db()
        self.assertIsNone(self.tache(6).date_realisation)
        self.assertEqual(self.activite.statut, StatutActivite.NON_DEMARREE)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Pas de PV de démarrage", mail.outbox[0].body)

    def test_renvoyer_sans_commentaire_refuse(self):
        s = self.soumettre_date(6, date(2026, 1, 15))
        with self.assertRaises(ValidationError):
            services.renvoyer(self.resp, s, "  ")

    def test_deux_modifications_une_seule_saisie(self):
        self.soumettre_date(6, date(2026, 1, 15))
        s = self.soumettre_date(6, date(2026, 1, 20))
        self.assertEqual(self.activite.saisies.filter(champ="date_realisation").count(), 1)
        self.assertEqual((s.ancienne_valeur, s.nouvelle_valeur), ("", "2026-01-20"))

    def test_correction_apres_renvoi_resoumet(self):
        s = self.soumettre_date(6, date(2026, 1, 15))
        services.renvoyer(self.resp, s, "Mauvaise date", aujourd_hui=AUJOURD_HUI)
        s = self.soumettre_date(6, date(2026, 1, 18))
        self.assertEqual(s.etat, EtatSaisie.SOUMISE)

    def test_cible_appliquee_seulement_a_la_validation(self):
        services.enregistrer_indicateur(self.agmo, self.activite,
                                        {"cible": Decimal("30"), "resultat_realise": Decimal("30")}, "Extension")
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.cible, 26)
        s = self.activite.saisies.get(champ="cible")
        self.assertEqual(s.commentaire_auteur, "Extension")
        services.valider(self.resp, s)
        self.activite.refresh_from_db()
        self.assertEqual((self.activite.cible, self.activite.cible_initiale), (30, 26))

    def test_deja_traitee(self):
        s = self.soumettre_date(6, date(2026, 1, 15))
        services.valider(self.resp, s)
        with self.assertRaises(ValidationError):
            services.valider(self.resp, s)


class EcranAValiderTests(BaseActivite):
    def setUp(self):
        services.enregistrer_realisation(self.agmo, self.tache(6), date(2026, 1, 15), aujourd_hui=AUJOURD_HUI)
        services.enregistrer_realisation(self.agmo, self.tache(1), date(2025, 9, 1), aujourd_hui=AUJOURD_HUI)

    def test_reserve_aux_responsables(self):
        self.client.force_login(self.agmo)
        self.assertEqual(self.client.get(reverse("a_valider")).status_code, 403)

    def test_liste_et_compteur(self):
        self.client.force_login(self.resp)
        r = self.client.get(reverse("a_valider"))
        self.assertContains(r, "F6 Étape 6")
        self.assertEqual(r.context["nb_a_valider"], 2)

    def test_validation_par_lot(self):
        self.client.force_login(self.resp)
        ids = list(services.saisies_a_valider(self.resp).values_list("pk", flat=True))
        self.client.post(reverse("a_valider"), {"action": "valider_lot", "saisie": ids})
        self.assertEqual(services.saisies_a_valider(self.resp).count(), 0)

    def test_renvoi_visible_dans_la_fiche_agmo(self):
        self.client.force_login(self.resp)
        s = services.saisies_a_valider(self.resp).get(tache__etape__ordre=6)
        self.client.post(reverse("a_valider"), {"action": "renvoyer", "id": s.pk, "commentaire": "Date à vérifier"})
        self.client.force_login(self.agmo)
        r = self.client.get(reverse("fiche_activite", args=["N001"]))
        self.assertContains(r, "Date à vérifier")
