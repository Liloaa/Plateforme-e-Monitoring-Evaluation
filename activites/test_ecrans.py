"""Tests des écrans Mes activités et fiche activité."""
from datetime import date, timedelta

from django.urls import reverse

from referentiels.choix import EtatSaisie

from .tests import BaseActivite


class EcransTests(BaseActivite):
    def setUp(self):
        self.client.force_login(self.agmo)

    def url_fiche(self):
        return reverse("fiche_activite", args=["N001"])

    def post_taches(self, modifs, extra=None):
        """Envoie le formset des 12 tâches avec les modifications {ordre: {champ: valeur}}."""
        taches = list(self.activite.taches.order_by("etape__ordre"))
        data = {"action": "taches", "t-TOTAL_FORMS": len(taches), "t-INITIAL_FORMS": len(taches),
                "t-MIN_NUM_FORMS": 0, "t-MAX_NUM_FORMS": 1000}
        for i, t in enumerate(taches):
            m = modifs.get(t.etape.ordre, {})
            data[f"t-{i}-id"] = t.id
            data[f"t-{i}-date_prevue"] = m.get("date_prevue", t.date_prevue or "")
            data[f"t-{i}-date_realisation"] = m.get("date_realisation", t.date_realisation or "")
            data[f"t-{i}-observation"] = m.get("observation", t.observation)
        data.update(extra or {})
        return self.client.post(self.url_fiche(), data)

    def test_mes_activites_affiche_le_perimetre(self):
        self.activite.entite_sr = self.autre
        self.activite.save(update_fields=["entite_sr"])
        r = self.client.get(reverse("mes_activites"))
        self.assertContains(r, "N001")
        self.assertContains(r, '<th scope="col">Responsable SR</th>', html=True)
        self.assertContains(r, '<td data-champ="Responsable SR" class="activites-colonne-entite">UCP</td>', html=True)

    def test_hors_perimetre_interdit(self):
        self.client.force_login(self.etranger)
        self.assertNotContains(self.client.get(reverse("mes_activites")), "N001")
        self.assertEqual(self.client.get(self.url_fiche()).status_code, 403)

    def test_page_de_connexion(self):
        self.client.logout()
        r = self.client.get(reverse("mes_activites"))
        self.assertRedirects(r, f"{reverse('login')}?next={reverse('mes_activites')}", fetch_redirect_response=False)

    def test_saisie_agmo_attend_la_validation(self):
        """RG8 : la date proposée par l'AgMo ne compte qu'après validation."""
        hier = date.today() - timedelta(days=1)
        r = self.post_taches({6: {"date_realisation": hier}})
        self.assertRedirects(r, self.url_fiche(), fetch_redirect_response=False)
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.statut, "Non démarrée")
        self.assertIsNone(self.activite.taches.get(etape__ordre=6).date_realisation)
        s = self.activite.saisies.get()
        self.assertEqual(s.etat, EtatSaisie.SOUMISE)
        # La fiche montre la proposition à l'AgMo, avec un avertissement.
        r = self.client.get(self.url_fiche())
        self.assertContains(r, "vos propositions en attente de validation")
        self.assertContains(r, hier.isoformat())
        # Validée par le Responsable UCP : la date devient officielle et le statut change.
        from . import services
        services.valider(self.resp, s)
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.statut, "En cours")
        self.assertEqual(self.activite.taches.get(etape__ordre=6).date_realisation, hier)

    def test_date_future_refusee(self):
        self.post_taches({6: {"date_realisation": date.today() + timedelta(days=3)}})
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.statut, "Non démarrée")

    def test_f4_apres_f6_refusee_meme_si_f5_vide(self):
        self.dater(6, date(2025, 3, 31))
        for extra in ({}, {"confirmer_recul": "1"}):
            r = self.post_taches({4: {"date_realisation": date.today()}}, extra)
            self.assertContains(r, "F4 : La date réalisée doit être au plus tard le 31/03/2025 (étape F6)")
            self.assertNotContains(r, "Je confirme ce recul")
            self.assertFalse(self.activite.saisies.exists())

    def test_recul_demande_confirmation(self):
        self.client.force_login(self.resp)  # saisies directes : le statut change tout de suite
        self.post_taches({7: {"date_realisation": date(2026, 1, 10)}})
        modifs = {7: {"date_realisation": ""}, 2: {"date_realisation": date(2026, 2, 10)}}
        r = self.post_taches(modifs)
        self.assertContains(r, "Je confirme ce recul de statut")
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.statut, "Terminée")
        self.post_taches(modifs, {"confirmer_recul": "1"})
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.statut, "Initiée")

    def test_justification_obligatoire_sous_le_seuil(self):
        r = self.client.post(self.url_fiche(), {"action": "indicateur", "cible": "26", "resultat_realise": "10"})
        self.assertContains(r, "Obligatoire")
        self.activite.refresh_from_db()
        self.assertIsNone(self.activite.resultat_realise)
        r = self.client.post(self.url_fiche(), {"action": "indicateur", "cible": "26", "resultat_realise": "10",
                                                "cause_ecarts": "Report de 2 sessions",
                                                "mesure_attenuation": "Sessions de rattrapage"})
        self.assertRedirects(r, self.url_fiche(), fetch_redirect_response=False)
        self.activite.refresh_from_db()
        self.assertIsNone(self.activite.resultat_realise)  # RG8 : proposition en attente
        self.assertEqual(self.activite.saisies.get(champ="resultat_realise").nouvelle_valeur, "10")

    def test_cible_agmo_en_attente_de_validation(self):
        self.client.post(self.url_fiche(), {"action": "indicateur", "cible": "30", "resultat_realise": "30",
                                            "motif_cible": "Ajout de 4 districts"})
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.cible, 26)  # cible officielle inchangée
        self.assertTrue(self.activite.saisies.filter(champ="cible", etat=EtatSaisie.SOUMISE).exists())

    def test_cible_sans_motif_refusee(self):
        r = self.client.post(self.url_fiche(), {"action": "indicateur", "cible": "30", "resultat_realise": "30"})
        self.assertContains(r, "motif")
