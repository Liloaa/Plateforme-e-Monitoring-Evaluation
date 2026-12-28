"""UC01 A1 : changement obligatoire du mot de passe à la première connexion."""
from django.test import TestCase
from django.urls import reverse

from .models import Utilisateur


class PremiereConnexionTests(TestCase):
    def setUp(self):
        self.user = Utilisateur.objects.create_superuser("admin", "admin@ucp.mg", "Temporaire2026!")
        self.client.force_login(self.user)

    def test_redirige_tant_que_le_mot_de_passe_n_est_pas_change(self):
        r = self.client.get("/admin/")
        self.assertRedirects(r, reverse("password_change"), fetch_redirect_response=False)

    def test_acces_libre_apres_changement(self):
        r = self.client.post(reverse("password_change"), {
            "old_password": "Temporaire2026!",
            "new_password1": "NouveauMotDePasse2026",
            "new_password2": "NouveauMotDePasse2026",
        })
        self.assertRedirects(r, reverse("password_change_done"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertFalse(self.user.doit_changer_mdp)
        self.assertEqual(self.client.get("/admin/").status_code, 200)


# --- Sécurité : connexion en deux étapes, verrouillage, demandes et gestion des comptes -----

from datetime import timedelta
from unittest import mock

import pyotp
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import override_settings
from django.utils import timezone

from journal.models import Evenement
from referentiels.models import Entite, Responsable

from . import securite, services
from .models import DemandeCompte

MDP = "MotDePasse2026x"


def code_actuel(user):
    user.refresh_from_db()
    return pyotp.TOTP(user.totp_secret).now()


@override_settings(DOUBLE_AUTHENTIFICATION=True)
class ConnexionDeuxEtapesTests(TestCase):
    def setUp(self):
        self.u = Utilisateur.objects.create_user("rakoto", "rakoto@ucp.mg", MDP, doit_changer_mdp=False,
                                                 est_admin_eme=True, etat="Actif")

    def connecter(self, mdp=MDP, identifiant="rakoto"):
        return self.client.post(reverse("login"), {"username": identifiant, "password": mdp})

    def test_premiere_fois_activer_puis_codes_de_secours(self):
        r = self.connecter()
        self.assertRedirects(r, reverse("accueil"), fetch_redirect_response=False)
        # Tout écran renvoie vers la double authentification, puis vers l'activation.
        r = self.client.get(reverse("mes_activites"))
        self.assertRedirects(r, reverse("double_auth"), fetch_redirect_response=False)
        r = self.client.get(reverse("double_auth"))
        self.assertRedirects(r, reverse("double_auth_activer"), fetch_redirect_response=False)
        r = self.client.get(reverse("double_auth_activer"))
        self.assertContains(r, "data:image/png;base64,")
        secret = self.client.session["totp_secret_en_cours"]
        r = self.client.post(reverse("double_auth_activer"), {"code": pyotp.TOTP(secret).now()})
        self.assertRedirects(r, reverse("codes_secours"), fetch_redirect_response=False)
        r = self.client.get(reverse("codes_secours"))
        self.assertEqual(len(r.context["codes"]), securite.NB_CODES_SECOURS)
        self.assertEqual(self.client.get(reverse("mes_activites")).status_code, 200)
        self.u.refresh_from_db()
        self.assertTrue(self.u.double_auth_active)

    def test_nouvelle_session_ouvre_le_tableau_de_bord(self):
        r = self.client.post(reverse("login"), {
            "username": "rakoto", "password": MDP, "next": reverse("tableau_taches"),
        })
        self.assertRedirects(r, reverse("accueil"), fetch_redirect_response=False)
        self.assertTrue(self.client.session["navigation_id"])

    def test_connexion_suivante_avec_code(self):
        self.u.totp_secret = pyotp.random_base32()
        self.u.save()
        self.connecter()
        self.assertRedirects(self.client.get(reverse("tableau_de_bord")), reverse("double_auth"),
                             fetch_redirect_response=False)
        r = self.client.post(reverse("double_auth"), {"code": "000000"})
        self.assertContains(r, "Code incorrect")
        r = self.client.post(reverse("double_auth"), {"code": code_actuel(self.u)})
        self.assertRedirects(r, reverse("accueil"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("accueil")), reverse("tableau_de_bord"))
        self.assertEqual(self.client.get(reverse("tableau_de_bord")).status_code, 200)

    def test_code_de_secours_a_usage_unique(self):
        self.u.totp_secret = pyotp.random_base32()
        self.u.save()
        codes = securite.generer_codes_secours(self.u)
        self.connecter()
        self.client.post(reverse("double_auth"), {"code": codes[0]})
        self.assertTrue(self.client.session["double_auth_ok"])
        self.client.post(reverse("logout"))
        self.connecter()
        r = self.client.post(reverse("double_auth"), {"code": codes[0]})
        self.assertContains(r, "Code incorrect")

    def test_interface_technique_protegee(self):
        self.u.is_staff = self.u.is_superuser = True
        self.u.totp_secret = pyotp.random_base32()
        self.u.save()
        self.assertRedirects(self.client.get("/admin/login/"), reverse("login"), fetch_redirect_response=False)
        self.connecter()
        self.assertRedirects(self.client.get("/admin/"), reverse("double_auth"), fetch_redirect_response=False)

    def test_verrouillage_apres_5_mots_de_passe_faux(self):
        for i in range(4):
            r = self.connecter("faux-mdp-123")
            self.assertContains(r, f"Encore {4 - i} essai")
        r = self.connecter("faux-mdp-123")
        self.assertContains(r, "compte verrouillé jusqu")
        r = self.connecter()  # même le bon mot de passe est refusé pendant 15 minutes
        self.assertContains(r, "compte verrouillé jusqu")
        self.assertTrue(Evenement.objects.filter(type=Evenement.VERROUILLAGE, utilisateur=self.u).exists())
        self.u.refresh_from_db()
        self.u.verrouille_jusqua = timezone.now() - timedelta(seconds=1)
        self.u.save()
        self.assertRedirects(self.connecter(), reverse("accueil"), fetch_redirect_response=False)

    def test_verrouillage_apres_5_codes_faux(self):
        self.u.totp_secret = pyotp.random_base32()
        self.u.save()
        self.connecter()
        for _ in range(4):
            self.client.post(reverse("double_auth"), {"code": "111111"})
        r = self.client.post(reverse("double_auth"), {"code": "111111"})
        self.assertRedirects(r, reverse("login"), fetch_redirect_response=False)
        self.u.refresh_from_db()
        self.assertTrue(self.u.est_verrouille())

    def test_mot_de_passe_temporaire_expire(self):
        self.u.doit_changer_mdp = True
        self.u.expiration_mdp_temporaire = timezone.now() - timedelta(hours=1)
        self.u.save()
        self.assertContains(self.connecter(), "a expiré")

    def test_premiere_connexion_mot_de_passe_puis_double_auth(self):
        self.u.doit_changer_mdp = True
        self.u.save()
        self.connecter()
        self.assertRedirects(self.client.get(reverse("mes_activites")), reverse("password_change"),
                             fetch_redirect_response=False)
        self.client.post(reverse("password_change"), {"old_password": MDP, "new_password1": "NouveauSecret2027",
                                                      "new_password2": "NouveauSecret2027"})
        self.assertRedirects(self.client.get(reverse("mes_activites")), reverse("double_auth"),
                             fetch_redirect_response=False)

    def test_journal_identifiant_inconnu(self):
        self.connecter(identifiant="personne")
        self.assertTrue(Evenement.objects.filter(type=Evenement.ECHEC, identifiant="personne").exists())


class MotDePasseTests(TestCase):
    def test_lettres_et_chiffres(self):
        v = securite.LettresEtChiffresValidator()
        with self.assertRaises(ValidationError):
            v.validate("seulementdeslettres")
        v.validate("lettres2026")

    def test_mot_de_passe_temporaire_genere_valide(self):
        from django.contrib.auth.password_validation import validate_password
        for _ in range(20):
            validate_password(securite.generer_mdp_temporaire())


class DemandeEtGestionTests(TestCase):
    def setUp(self):
        self.admin = Utilisateur.objects.create_user("adm", "adm@ucp.mg", MDP, est_admin_eme=True,
                                                     doit_changer_mdp=False, etat="Actif")
        self.dsb = Entite.objects.create(sigle="DGFS/DSSB")
        self.gp = Responsable.objects.create(code="GP")

    def demande(self, **kw):
        d = {"prenom": "Hery", "nom": "Rabe", "email": "hery@sante.gov.mg", "telephone": "034", "fonction": "Chef",
             "role_demande": "AgMo", "entite": self.dsb.pk, "responsable": "", "justification": "Suivi"}
        d.update(kw)
        return self.client.post(reverse("demande_compte"), d)

    def test_demande_publique_previent_l_admin(self):
        r = self.demande()
        self.assertContains(r, "Demande envoyée")
        self.assertEqual(mail.outbox[0].to, ["adm@ucp.mg"])
        self.assertContains(self.demande(), "attend déjà")

    def test_agmo_sans_entite_refuse(self):
        self.assertContains(self.demande(entite=""), "Indiquez votre entité")

    def test_valider_la_demande_cree_le_compte_et_envoie_l_email(self):
        self.demande()
        d = DemandeCompte.objects.get()
        self.client.force_login(self.admin)
        r = self.client.get(reverse("comptes_demande", args=[d.pk]))
        form = r.context["form"]
        self.assertEqual(form.initial["username"], "hery.rabe")
        data = {k: v for k, v in form.initial.items() if v not in (None, False)}
        data.update(action="valider", confirmation=f"valider:{d.pk}", entite=self.dsb.pk, role="AgMo")
        r = self.client.post(reverse("comptes_demande", args=[d.pk]), data)
        self.assertRedirects(r, reverse("comptes"), fetch_redirect_response=False)
        u = Utilisateur.objects.get(username="hery.rabe")
        self.assertTrue(u.doit_changer_mdp and u.est_agmo and u.is_active)
        self.assertAlmostEqual((u.expiration_mdp_temporaire - timezone.now()).total_seconds(), 72 * 3600, delta=60)
        self.assertIn(data["mdp_temporaire"], mail.outbox[-1].body)
        d.refresh_from_db()
        self.assertEqual((d.etat, d.compte), ("Actif", u))

    def test_refus_avec_motif(self):
        self.demande()
        d = DemandeCompte.objects.get()
        self.client.force_login(self.admin)
        self.client.post(reverse("comptes_demande", args=[d.pk]), {"action": "refuser", "confirmation": f"refuser:{d.pk}", "motif_refus": ""})
        d.refresh_from_db()
        self.assertEqual(d.etat, "En attente")
        self.client.post(reverse("comptes_demande", args=[d.pk]), {"action": "refuser", "confirmation": f"refuser:{d.pk}", "motif_refus": "Hors périmètre"})
        d.refresh_from_db()
        self.assertEqual(d.etat, "Refusé")
        self.assertIn("Hors périmètre", mail.outbox[-1].body)

    def test_deux_agmo_au_plus_par_entite(self):
        for i in range(2):
            u = Utilisateur(username=f"a{i}", email=f"a{i}@x.mg", est_agmo=True, entite=self.dsb)
            services.creer_compte(self.admin, u, securite.generer_mdp_temporaire())
        with self.assertRaises(ValidationError):
            services.creer_compte(self.admin, Utilisateur(username="a3", email="a3@x.mg", est_agmo=True, entite=self.dsb),
                                  securite.generer_mdp_temporaire())

    def test_dernier_admin_protege(self):
        autre = Utilisateur.objects.create_user("autre", "o@x.mg", MDP, est_agmo=True, entite=self.dsb)
        with self.assertRaises(ValidationError):
            services.desactiver(self.admin, self.admin)
        # Retirer son rôle au dernier administrateur (en lui laissant un rôle AgMo) est refusé.
        cible = Utilisateur.objects.get(pk=self.admin.pk)
        cible.est_admin_eme, cible.est_agmo, cible.entite = False, True, Entite.objects.create(sigle="UCP")
        with self.assertRaisesMessage(ValidationError, "dernier administrateur"):
            services.modifier_compte(self.admin, cible)
        self.assertTrue(autre.is_active)

    def test_actions_sur_un_compte(self):
        u = services.creer_compte(self.admin, Utilisateur(username="lead", email="lead@x.mg", est_responsable_ucp=True,
                                                          responsable=self.gp), securite.generer_mdp_temporaire())
        u.totp_secret = "ABC"
        u.verrouille_jusqua = timezone.now() + timedelta(minutes=10)
        u.save()
        self.client.force_login(self.admin)
        for action in ("double_auth", "deverrouiller", "desactiver"):
            self.client.post(reverse("comptes_action", args=[u.pk]), {"action": action, "confirmation": f"{action}:{u.pk}"})
        u.refresh_from_db()
        self.assertEqual((u.totp_secret, u.est_verrouille(), u.is_active, u.etat), ("", False, False, "Désactivé"))
        r = self.client.post(reverse("comptes_compte", args=[u.pk]), {"action": "mdp", "confirmation": f"mdp:{u.pk}", "mdp_temporaire": "Nouveau2027ab"})
        self.assertRedirects(r, reverse("comptes_compte", args=[u.pk]), fetch_redirect_response=False)
        self.assertIn("Nouveau2027ab", mail.outbox[-1].body)

    def test_reserve_admin(self):
        u = Utilisateur.objects.create_user("x", "x@x.mg", MDP, est_agmo=True, entite=self.dsb, doit_changer_mdp=False)
        self.client.force_login(u)
        for nom in ("comptes", "comptes_nouveau", "journal_securite"):
            self.assertEqual(self.client.get(reverse(nom)).status_code, 403)

    def test_mdp_oublie_ne_revele_rien(self):
        r1 = self.client.post(reverse("mdp_oublie"), {"email": "inconnu@x.mg"})
        r2 = self.client.post(reverse("mdp_oublie"), {"email": "adm@ucp.mg"})
        self.assertContains(r1, "Si un compte actif")
        self.assertContains(r2, "Si un compte actif")



class EmailBackendEnPanne:
    """Simule un serveur d'envoi qui refuse la connexion."""
    def __init__(self, *a, **k):
        pass

    def send_messages(self, messages):
        raise ConnectionRefusedError("serveur injoignable")


import sys as _sys
_sys.modules[__name__].EmailBackendEnPanne = EmailBackendEnPanne


class IdentifiantEtEmailTests(TestCase):
    def setUp(self):
        self.admin = Utilisateur.objects.create_user("adm", "adm@ucp.mg", MDP, est_admin_eme=True,
                                                     doit_changer_mdp=False, etat="Actif")
        self.dsb = Entite.objects.create(sigle="DGFS/DSSB")
        self.client.force_login(self.admin)

    def test_identifiant_prenom_nom(self):
        self.assertEqual(services.identifiant_propose("Hery Nirina", "Rabé"), "hery-nirina.rabe")
        self.assertEqual(services.identifiant_propose("Ève", "N'Diaye"), "eve.n-diaye")
        Utilisateur.objects.create_user("hery.rabe", "x@x.mg", MDP)
        self.assertEqual(services.identifiant_propose("Hery", "Rabe"), "hery.rabe2")

    def creer(self):
        return self.client.post(reverse("comptes_nouveau"), {
            "action": "creer", "confirmation": "creer:nouveau",
            "username": "voahirana.rakoto", "first_name": "Voahirana", "last_name": "Rakoto", "email": "v@sante.mg",
            "role": "AgMo", "entite": self.dsb.pk, "mdp_temporaire": "Temporaire2026x"}, follow=True)

    def test_email_envoye(self):
        r = self.creer()
        self.assertContains(r, "envoyés à v@sante.mg")
        self.assertEqual(mail.outbox[-1].to, ["v@sante.mg"])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.console.EmailBackend")
    def test_mode_developpement_l_ecran_le_dit(self):
        with mock.patch("sys.stdout"):
            r = self.creer()
        self.assertContains(r, "n&#x27;est PAS parti")
        self.assertContains(r, "Temporaire2026x")
        self.assertContains(r, "voahirana.rakoto")
        self.assertContains(self.client.get(reverse("comptes")), "Mode développement")

    @override_settings(EMAIL_BACKEND="comptes.tests.EmailBackendEnPanne")
    def test_serveur_d_envoi_en_panne(self):
        r = self.creer()
        self.assertContains(r, "refusé ou n&#x27;a pas répondu")
        self.assertTrue(Utilisateur.objects.filter(username="voahirana.rakoto").exists())

    def test_confirmation_de_demande_annonce_l_identifiant(self):
        self.client.logout()
        r = self.client.post(reverse("demande_compte"), {
            "prenom": "Fara", "nom": "Andria", "email": "fara@sante.mg", "role_demande": "AgMo", "entite": self.dsb.pk})
        self.assertContains(r, "fara.andria")
