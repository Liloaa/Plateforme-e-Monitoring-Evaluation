"""Tableau de bord public : publié seulement sur décision de l'admin, et seulement des chiffres agrégés."""
from django.urls import reverse

from activites.tests import BaseActivite
from comptes.models import Utilisateur
from referentiels.models import Parametre


class PublicTests(BaseActivite):
    def publier(self, oui=True):
        Parametre.objects.update_or_create(programme=self.prog, cle=Parametre.VUE_PUBLIQUE,
                                           defaults={"valeur": "1" if oui else "0"})

    def test_non_publie_par_defaut(self):
        r = self.client.get(reverse("public"))
        self.assertContains(r, "pas encore publiée")
        self.assertNotContains(r, "Budget pluriannuel")

    def test_apercu_pour_l_admin_seulement(self):
        self.client.force_login(self.agmo)
        self.assertContains(self.client.get(reverse("public")), "pas encore publiée")
        admin = Utilisateur.objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True, doit_changer_mdp=False)
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("public")), "Aperçu administrateur")

    def test_publie_sans_compte_et_sans_detail(self):
        self.publier()
        self.activite.cause_ecarts = "Commentaire interne confidentiel"
        self.activite.save()
        r = self.client.get(reverse("public"))
        self.assertContains(r, "Budget pluriannuel")
        self.assertNotContains(r, self.activite.intitule)
        self.assertNotContains(r, self.activite.code_tom2pro)
        self.assertNotContains(r, "Commentaire interne confidentiel")
        self.assertNotContains(r, self.agmo.username)
        self.assertNotContains(r, "Aperçu administrateur")

    def test_lien_sur_la_page_de_connexion(self):
        self.assertNotContains(self.client.get(reverse("login")), "tableau de bord public")
        self.publier()
        self.assertContains(self.client.get(reverse("login")), "tableau de bord public")

    def test_reglage_dans_les_parametres(self):
        admin = Utilisateur.objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True, doit_changer_mdp=False)
        self.client.force_login(admin)
        self.client.post(reverse("parametrage_parametres"), {"seuil_ecarts": "100", "delai_attente": "7", "objectif_absorption": "80", "vue_publique": "on"})
        self.assertEqual(Parametre.lire(self.prog, Parametre.VUE_PUBLIQUE), "1")
        self.client.post(reverse("parametrage_parametres"), {"seuil_ecarts": "100", "delai_attente": "7", "objectif_absorption": "80"})
        self.assertEqual(Parametre.lire(self.prog, Parametre.VUE_PUBLIQUE), "0")
