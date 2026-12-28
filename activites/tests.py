"""Tests des règles de gestion des activités (RG2, RG3, RG6, périmètre, UC09)."""
from datetime import date
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from comptes.models import Utilisateur
from referentiels.choix import Delai, EtatSaisie, StatutActivite
from referentiels.models import (
    ElementCout, Entite, EtapeReference, GroupeCout, Intervention, Module, Programme, Responsable,
    TypeActivite,
)

from . import services
from .models import Activite

AUJOURD_HUI = date(2026, 12, 10)


class BaseActivite(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.prog = Programme.objects.create(code="T", libelle="Test", date_debut=date(2024, 7, 1),
                                            date_fin=date(2026, 12, 31))
        module = Module.objects.create(programme=cls.prog, libelle="M")
        inter = Intervention.objects.create(module=module, libelle="I")
        groupe = GroupeCout.objects.create(code="TRC", numero=2, libelle="Travel")
        elem = ElementCout.objects.create(groupe=groupe, code="2.1", libelle="Indemnités")
        cls.type_f = TypeActivite.objects.create(code="F", libelle="Atelier")
        statuts = ["Initiée", "Initiée", "Initiée", "Démarrée", "En cours", "En cours", "Terminée",
                   "Terminée", "Terminée", "Terminée", "Terminée", "Abandonnée"]
        for i, s in enumerate(statuts, start=1):
            EtapeReference.objects.create(type=cls.type_f, ordre=i, libelle=f"Étape {i}", statut_associe=s)
        cls.dsb = Entite.objects.create(sigle="DGFS/DSSB")
        cls.autre = Entite.objects.create(sigle="UCP")
        cls.cp = Responsable.objects.create(code="CP SC-RH-O2")
        cls.activite = Activite.objects.create(
            programme=cls.prog, code_tom2pro="N001", code_activite=1, intitule="Réunions CCDS",
            intervention=inter, element_cout=elem, type=cls.type_f, responsable_pr=cls.cp,
            entite_agmo=cls.dsb, budget_pluriannuel=Decimal("1000"), realisation_cumulee=Decimal("600"),
            cible=Decimal("26"),
        )
        services.generer_taches(cls.activite)
        cls.agmo = Utilisateur.objects.create_user("agmo", "agmo@x.mg", "motdepasse123", est_agmo=True,
                                                   entite=cls.dsb, doit_changer_mdp=False)
        cls.resp = Utilisateur.objects.create_user("resp", "resp@x.mg", "motdepasse123",
                                                   est_responsable_ucp=True, responsable=cls.cp,
                                                   doit_changer_mdp=False)
        cls.etranger = Utilisateur.objects.create_user("autre", "autre@x.mg", "motdepasse123", est_agmo=True,
                                                       entite=cls.autre, doit_changer_mdp=False)

    def tache(self, ordre):
        return self.activite.taches.get(etape__ordre=ordre)

    def dater(self, ordre, d):
        t = self.tache(ordre)
        t.date_realisation = d
        t.save()


class StatutTests(BaseActivite):
    def test_aucune_date_non_demarree(self):
        self.assertEqual(services.calculer_statut(self.activite), StatutActivite.NON_DEMARREE)

    def test_date_la_plus_recente(self):
        self.dater(1, date(2025, 1, 10))
        self.dater(7, date(2025, 3, 1))
        self.assertEqual(services.calculer_statut(self.activite), StatutActivite.TERMINEE)

    def test_date_plus_recente_sur_etape_anterieure(self):
        # Règle d'Excel (date la plus récente), cas de l'activité 44 : le statut recule.
        self.dater(5, date(2025, 2, 1))
        self.dater(2, date(2025, 3, 1))
        self.assertEqual(services.calculer_statut(self.activite), StatutActivite.INITIEE)

    def test_egalite_de_dates_etape_la_plus_avancee(self):
        self.dater(4, date(2025, 2, 1))
        self.dater(6, date(2025, 2, 1))
        self.assertEqual(services.calculer_statut(self.activite), StatutActivite.EN_COURS)

    def test_abandonnee(self):
        self.dater(12, date(2025, 5, 1))
        self.assertEqual(services.calculer_statut(self.activite), StatutActivite.ABANDONNEE)


class DelaiTests(BaseActivite):
    def test_en_retard(self):
        t = self.tache(3)
        t.date_prevue = date(2026, 11, 1)
        t.save()
        self.assertEqual(services.calculer_delai(self.activite, StatutActivite.INITIEE, AUJOURD_HUI),
                         Delai.EN_RETARD)

    def test_sans_objet_si_terminee(self):
        self.assertEqual(services.calculer_delai(self.activite, StatutActivite.TERMINEE, AUJOURD_HUI),
                         Delai.SANS_OBJET)


class CalculsExcelTests(BaseActivite):
    def test_absorption_restant_forecast(self):
        a = self.activite
        self.assertEqual(a.taux_absorption(), Decimal("0.6"))
        self.assertEqual(a.budget_restant(), Decimal("400"))
        self.assertEqual(a.forecast_effectif(), Decimal("400"))  # sans engagement : budget restant
        self.assertEqual(a.realisation_previsionnelle(), Decimal("1000"))
        a.engagement = Decimal("150")
        self.assertEqual(a.forecast_effectif(), Decimal("250"))  # budget restant − engagement
        self.assertEqual(a.realisation_previsionnelle(), Decimal("850"))

    def test_resultat_vide_n_est_pas_zero(self):
        self.assertIsNone(self.activite.taux_physique())

    def test_contribution_au_module(self):
        """Q4 : Pᵢ = (résultat / cible) × budget de l'activité / budget du module."""
        self.assertIsNone(self.activite.contribution_module())
        self.activite.resultat_realise = Decimal("13")
        attendu = (Decimal("13") / self.activite.cible) * self.activite.budget_pluriannuel / self.activite.budget_module()
        self.assertEqual(self.activite.contribution_module(), attendu)
        self.assertEqual(self.activite.contribution_module(budget_module=0), None)

    def test_justification_obligatoire_sous_le_seuil(self):
        self.activite.resultat_realise = Decimal("20")
        self.assertTrue(services.justification_obligatoire(self.activite))
        self.activite.resultat_realise = Decimal("26")
        self.assertFalse(services.justification_obligatoire(self.activite))


class SaisieRealisationTests(BaseActivite):
    def test_agmo_saisie_soumise_et_statut_recalcule(self):
        res = services.enregistrer_realisation(self.agmo, self.tache(6), date(2026, 1, 15),
                                               aujourd_hui=AUJOURD_HUI)
        # RG8 : proposition en attente, statut officiel inchangé, statut proposé indiqué.
        self.assertTrue(res["en_attente"])
        self.assertEqual(res["nouveau_statut"], StatutActivite.NON_DEMARREE)
        self.assertEqual(res["statut_propose"], StatutActivite.EN_COURS)
        self.assertEqual(self.activite.saisies.get().etat, EtatSaisie.SOUMISE)

    def test_responsable_saisie_validee_directement(self):
        services.enregistrer_realisation(self.resp, self.tache(6), date(2026, 1, 15), aujourd_hui=AUJOURD_HUI)
        self.assertEqual(self.activite.saisies.get().etat, EtatSaisie.VALIDEE)

    def test_hors_perimetre_refuse(self):
        with self.assertRaises(PermissionDenied):
            services.enregistrer_realisation(self.etranger, self.tache(6), date(2026, 1, 15),
                                             aujourd_hui=AUJOURD_HUI)

    def test_date_future_refusee(self):
        with self.assertRaises(ValidationError):
            services.enregistrer_realisation(self.agmo, self.tache(6), date(2027, 1, 1), aujourd_hui=AUJOURD_HUI)

    def test_recul_signale(self):
        services.enregistrer_realisation(self.resp, self.tache(7), date(2026, 1, 15), aujourd_hui=AUJOURD_HUI)
        res = services.enregistrer_realisation(self.resp, self.tache(7), None, aujourd_hui=AUJOURD_HUI)
        self.assertTrue(res["recul"])


class ExplicationTests(BaseActivite):
    def test_etape_determinante_retard_et_sautees(self):
        t1 = self.tache(1)
        t1.date_prevue = date(2026, 7, 2)
        t1.save()
        self.dater(6, date(2026, 3, 1))
        ex = services.explication(self.activite, aujourd_hui=AUJOURD_HUI)
        self.assertEqual(ex["determinante"].etape.ordre, 6)
        self.assertEqual([(t.etape.ordre, j) for t, j in ex["en_retard"]], [(1, 161)])
        self.assertEqual([t.etape.ordre for t in ex["sautees"]], [1, 2, 3, 4, 5])
