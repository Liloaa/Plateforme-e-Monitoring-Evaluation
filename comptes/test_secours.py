from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from comptes.models import Utilisateur
from journal.models import Evenement


class SecoursCompteTests(TestCase):
    def test_nouveau_mot_de_passe_et_double_auth(self):
        u = Utilisateur.objects.create_user("hery.rabe", "h@x.mg", "AncienMdp2026", doit_changer_mdp=False,
                                            est_admin_eme=True, totp_secret="ABC", nb_echecs=5)
        sortie = StringIO()
        call_command("secours_compte", "hery.rabe", "--double-auth", stdout=sortie)
        mdp = sortie.getvalue().split("72 heures) : ")[1].split()[0]
        u.refresh_from_db()
        self.assertTrue(u.check_password(mdp))
        self.assertTrue(u.doit_changer_mdp)
        self.assertEqual((u.totp_secret, u.nb_echecs), ("", 0))
        self.assertTrue(Evenement.objects.filter(utilisateur=u, detail__startswith="Accès de secours").exists())

    def test_liste_des_administrateurs(self):
        Utilisateur.objects.create_user("admin.ucp", "a@x.mg", "motdepasse123", est_admin_eme=True)
        sortie = StringIO()
        call_command("secours_compte", stdout=sortie)
        self.assertIn("admin.ucp", sortie.getvalue())
