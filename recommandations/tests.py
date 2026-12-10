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
