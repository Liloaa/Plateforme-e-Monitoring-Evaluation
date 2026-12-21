"""Alertes du lundi et tâches de fond."""
from datetime import date, datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from activites.models import Activite
from activites.tests import BaseActivite
from comptes.models import Utilisateur
from imports import taches
from imports.models import TacheFond
from referentiels.choix import EtatSaisie

from . import services
from .models import AlerteEcheance, AlerteEnvoyee

TANA = ZoneInfo("Indian/Antananarivo")


class AlertesTests(BaseActivite):
    def setUp(self):
        super().setUp()
        self.agmo.email, self.resp.email = "agmo@x.mg", "resp@x.mg"
        self.agmo.save(); self.resp.save()
        self.lundi = date(2026, 12, 14)

    def retarder(self):
        t = self.activite.taches.order_by("etape__ordre").first()
        t.date_prevue = self.lundi - timedelta(days=10)
        t.save()
        return t

    def test_rien_a_signaler_pas_d_email(self):
        r = services.envoyer_alertes(self.lundi)
        self.assertEqual(r["envoyees"], 0)
        self.assertEqual(len(mail.outbox), 0)

    def test_tache_en_retard_un_email_par_destinataire(self):
        self.retarder()
        r = services.envoyer_alertes(self.lundi)
        self.assertEqual((r["echeances"], r["echeances_envoyees"], r["envoyees"]), (1, 2, 0))
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["agmo@x.mg", "resp@x.mg"])
        m = next(m for m in mail.outbox if m.to == ["agmo@x.mg"])
        self.assertEqual(m.subject, "[e-M&E Alerte] Tâche T1 en retard de 10j - N001")
        for attendu in ("Activité : N001 — Réunions CCDS", "Tâche : T1 — Étape 1", "Date prévue : 04/12/2026",
                        "Jours restants : échéance dépassée de 10 jours", "Lien direct : ", "/activites/N001/",
                        "en tant que : AgMo"):
            self.assertIn(attendu, m.body)
        self.assertIn("Responsable PR", next(m for m in mail.outbox if m.to == ["resp@x.mg"]).body)

    def test_echeance_dans_les_30_jours(self):
        t = self.activite.taches.order_by("etape__ordre").first()
        t.date_prevue = self.lundi + timedelta(days=10)
        t.save()
        e = services.echeances(self.lundi)
        self.assertEqual([x["objet"] for x in e], ["[e-M&E Alerte] Tâche T1 échéance dans 10j - N001"])
        self.assertIn("Jours restants : 10 jours", "\n".join(e[0]["lignes"]))
        t.date_prevue = self.lundi + timedelta(days=31)
        t.save()
        self.assertEqual(services.echeances(self.lundi), [])
        t.date_prevue = self.lundi + timedelta(days=5)
        t.date_realisation = self.lundi
        t.save()
        self.assertEqual(services.echeances(self.lundi), [])  # déjà réalisée : plus d'alerte
        # Une activité close ne déclenche plus d'alerte.
        t.date_realisation = None
        t.save()
        Activite.objects.filter(pk=self.activite.pk).update(statut="Terminée")
        self.assertEqual(services.echeances(self.lundi), [])

    def test_responsable_sr_destinataire(self):
        self.retarder()
        sr = self.etranger  # compte de l'entité « UCP »
        self.activite.entite_sr = self.autre
        self.activite.save()
        roles = dict((u.username, r) for u, r in services.destinataires_tache(self.activite))
        self.assertEqual(roles, {"agmo": ["AgMo"], "resp": ["Responsable PR"], "autre": ["Responsable SR"]})
        services.envoyer_alertes(self.lundi)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["agmo@x.mg", "autre@x.mg", "resp@x.mg"])
        # Même entité AgMo et SR : un seul e-mail, avec les deux rôles.
        self.activite.entite_sr = self.dsb
        self.activite.save()
        roles = dict((u.username, r) for u, r in services.destinataires_tache(self.activite))
        self.assertEqual(roles["agmo"], ["AgMo", "Responsable SR"])
        sr.is_active = False
        sr.save()
        self.assertNotIn("autre", [u.username for u, _ in services.destinataires_tache(self.activite)])

    def test_recommandation_un_email_par_echeance(self):
        from recommandations.models import Axe, Evaluation, Recommandation
        r = Recommandation.objects.create(axe=Axe.objects.create(evaluation=Evaluation.objects.create(programme=self.prog, titre="Éval"), libelle="Gouvernance"), numero=12, sous_theme="Comités",
                                          lead=self.cp, date_indicative=self.lundi + timedelta(days=10))
        r.entites_liees.add(self.dsb)
        e = [x for x in services.echeances(self.lundi) if x["type"] == "reco"]
        self.assertEqual(e[0]["objet"], "[e-M&E Alerte] Recommandation N°12 échéance dans 10j")
        self.assertEqual({u.username: ro for u, ro in e[0]["destinataires"]},
                         {"resp": ["Lead"], "agmo": ["AgMo de l'entité"]})
        r.statut = "Réalisé"
        r.save()
        self.assertEqual([x for x in services.echeances(self.lundi) if x["type"] == "reco"], [])

    def test_une_fois_par_semaine_sauf_forcer(self):
        self.retarder()
        services.envoyer_alertes(self.lundi)
        r = services.envoyer_alertes(self.lundi + timedelta(days=2))
        self.assertEqual((r["echeances_envoyees"], r["echeances_deja"]), (0, 2))
        r = services.envoyer_alertes(self.lundi + timedelta(days=2), forcer=True)
        self.assertEqual(r["echeances_envoyees"], 2)
        # La semaine suivante, l'alerte repart tant que la tâche n'est pas réalisée.
        r = services.envoyer_alertes(self.lundi + timedelta(days=7))
        self.assertEqual(r["echeances_envoyees"], 2)
        self.assertIn("en retard de 17j", mail.outbox[-1].subject)

    def test_envoi_en_echec_repart_au_passage_suivant(self):
        """Serveur d'envoi injoignable : rien n'est noté comme envoyé, l'alerte repart au passage suivant."""
        from unittest import mock
        self.retarder()
        with mock.patch("django.core.mail.backends.locmem.EmailBackend.send_messages", side_effect=OSError("réseau")), \
                self.assertLogs("eme.alertes", level="WARNING"):
            r = services.envoyer_alertes(self.lundi)
        self.assertEqual((r["echeances_envoyees"], r["echecs"] > 0), (0, True))
        self.assertFalse(AlerteEcheance.objects.exists())
        r = services.envoyer_alertes(self.lundi + timedelta(days=1))
        self.assertEqual((r["echeances_envoyees"], r["echecs"]), (2, 0))

    def test_recapitulatif_une_fois_par_semaine(self):
        from activites.models import Saisie
        s = Saisie.objects.create(activite=self.activite, champ="resultat_realise", ancienne_valeur="",
                                  nouvelle_valeur="3", etat=EtatSaisie.RENVOYEE, auteur=self.agmo,
                                  commentaire_valideur="À vérifier")
        Saisie.objects.filter(pk=s.pk).update(date_decision=timezone.now())
        auj = timezone.localdate()
        r = services.envoyer_alertes(auj)
        self.assertEqual(r["envoyees"], 1)
        self.assertEqual(mail.outbox[-1].subject, "e-M&E : vos points de la semaine")
        r = services.envoyer_alertes(auj)
        self.assertEqual((r["envoyees"], r["deja"]), (0, 1))

    def test_delai_recalcule(self):
        self.retarder()
        self.activite.delai = "Dans le temps"
        self.activite.save()
        services.envoyer_alertes(self.lundi)
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.delai, "En retard")

    def test_saisie_en_attente_depuis_plus_de_7_jours(self):
        from activites.models import Saisie
        s = Saisie.objects.create(activite=self.activite, champ="resultat_realise", ancienne_valeur="",
                                  nouvelle_valeur="3", etat=EtatSaisie.SOUMISE, auteur=self.agmo)
        Saisie.objects.filter(pk=s.pk).update(date_soumission=timezone.now() - timedelta(days=3))
        self.assertFalse(services.contenu_pour(self.resp, timezone.localdate()))
        Saisie.objects.filter(pk=s.pk).update(date_soumission=timezone.now() - timedelta(days=8))
        titres = [t for t, _ in services.contenu_pour(self.resp, timezone.localdate())]
        self.assertTrue(any("attendent votre validation" in t for t in titres))

    def test_ecran_reserve_et_envoi_par_tache(self):
        self.client.force_login(self.resp)
        self.assertEqual(self.client.get(reverse("alertes")).status_code, 403)
        admin = Utilisateur.objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True, doit_changer_mdp=False)
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("alertes")).status_code, 200)
        r = self.client.post(reverse("alertes_envoyer"))
        t = TacheFond.objects.get(type=TacheFond.ALERTES)
        self.assertRedirects(r, reverse("tache", args=[t.pk]), fetch_redirect_response=False)
        self.assertEqual(taches.traiter_file(), 1)
        t.refresh_from_db()
        self.assertEqual(t.etat, TacheFond.TERMINEE)
        self.assertContains(self.client.get(reverse("tache", args=[t.pk])), "récapitulatif(s) envoyé(s)")


class PlanificationTests(TestCase):
    def test_lundi_8h_une_seule_fois(self):
        self.assertIsNone(taches.planifier(datetime(2026, 12, 14, 7, 59, tzinfo=TANA)))
        self.assertIsNotNone(taches.planifier(datetime(2026, 12, 14, 8, 0, tzinfo=TANA)))
        self.assertIsNone(taches.planifier(datetime(2026, 12, 14, 15, 0, tzinfo=TANA)))
        self.assertIsNone(taches.planifier(datetime(2026, 12, 15, 9, 0, tzinfo=TANA)))  # mardi : déjà fait cette semaine
        # PC éteint tout le lundi 28/12 : rattrapage le mercredi 30/12, une seule fois.
        self.assertIsNotNone(taches.planifier(datetime(2026, 12, 30, 7, 0, tzinfo=TANA)))
        self.assertIsNone(taches.planifier(datetime(2026, 12, 31, 9, 0, tzinfo=TANA)))
        self.assertIsNotNone(taches.planifier(datetime(2026, 12, 21, 9, 0, tzinfo=TANA)))  # semaine suivante

    def test_echec_enregistre(self):
        t = taches.creer(TacheFond.IMPORT_RMA, chemin="/nulle/part.xlsx")
        taches.executer(t)
        t.refresh_from_db()
        self.assertEqual(t.etat, TacheFond.ECHEC)
        self.assertIn("ImportRefuse", t.message)  # message clair enregistré dans la tâche

    def test_une_tache_n_est_executee_qu_une_fois(self):
        t = taches.creer(TacheFond.ALERTES, semaine="x")
        self.assertTrue(taches.executer(t))
        self.assertFalse(taches.executer(t))

    def test_executeur_actif(self):
        self.assertFalse(taches.executeur_actif())
        taches.signaler_activite()
        self.assertTrue(taches.executeur_actif())


class EmailTestTests(BaseActivite):
    def test_email_de_test(self):
        from django.contrib.auth import get_user_model
        admin = get_user_model().objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True, doit_changer_mdp=False)
        self.client.force_login(self.agmo)
        self.assertEqual(self.client.post(reverse("alertes_tester")).status_code, 403)
        self.client.force_login(admin)
        r = self.client.post(reverse("alertes_tester"), follow=True)
        self.assertContains(r, "E-mail de test envoyé à adm@x.mg")
        self.assertEqual(mail.outbox[-1].subject, "[e-M&E] E-mail de test")
        self.assertContains(self.client.get(reverse("alertes")), "E-mail de test à mon adresse")
