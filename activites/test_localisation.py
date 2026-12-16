"""V2 : localisation des activités (zones OCHA), filtre par région et carte du tableau de bord."""
from django.urls import reverse

from activites.tests import BaseActivite
from rma.models import ZoneAdmin
from tableaux_de_bord.views import calculer, carte_activites


class LocalisationTests(BaseActivite):
    def setUp(self):
        super().setUp()
        self.mg = ZoneAdmin.objects.create(pcode="MG", niveau=0, nom="Madagascar")
        self.r11 = ZoneAdmin.objects.create(pcode="MG11", niveau=1, nom="Analamanga", parent=self.mg)
        self.r12 = ZoneAdmin.objects.create(pcode="MG12", niveau=1, nom="Vakinankaratra", parent=self.mg)
        self.d = ZoneAdmin.objects.create(pcode="MG11101", niveau=2, nom="Antananarivo Renivohitra", parent=self.r11)
        self.c = ZoneAdmin.objects.create(pcode="MG11101001", niveau=3, nom="1er Arrondissement", parent=self.d)

    def test_commune_comptee_dans_sa_region(self):
        self.activite.zones.set([self.c])
        self.assertEqual(self.activite.localisation, "1er Arrondissement")
        activites, total, _, _ = calculer({"region": "MG11"})
        self.assertEqual(total["nombre_activites"], 1)
        self.assertEqual(calculer({"region": "MG12"})[1]["nombre_activites"], 0)
        carte = carte_activites(activites)
        self.assertEqual(carte["regions"]["MG11"]["nb"], 1)
        self.assertEqual(carte["regions"]["MG12"]["nb"], 0)

    def test_national_et_non_localisee(self):
        self.assertEqual(calculer({"region": "aucune"})[1]["nombre_activites"], 1)
        self.activite.zones.set([self.mg])
        self.assertEqual(self.activite.localisation, "National")
        self.assertEqual(calculer({"region": "national"})[1]["nombre_activites"], 1)
        self.assertEqual(calculer({"region": "aucune"})[1]["nombre_activites"], 0)

    def test_deux_regions_comptent_une_fois_chacune_sans_doublon(self):
        self.activite.zones.set([self.d, self.c, self.r12])
        activites, total, _, _ = calculer({"region": "MG11"})
        self.assertEqual(total["nombre_activites"], 1)  # pas de doublon malgré deux zones dans MG11
        carte = carte_activites(calculer({})[0])
        self.assertEqual((carte["regions"]["MG11"]["nb"], carte["regions"]["MG12"]["nb"]), (1, 1))

    def test_api_et_liste_filtrees(self):
        self.activite.zones.set([self.d])
        self.client.force_login(self.agmo)
        d = self.client.get(reverse("api_tableau_de_bord"), {"region": "MG11"}).json()
        self.assertEqual(d["total"]["nombre_activites"], 1)
        self.assertEqual(d["carte"]["regions"]["MG11"]["nb"], 1)
        self.assertIn({"valeur": "MG11", "libelle": "Analamanga"}, d["choix"]["region"])
        r = self.client.get(reverse("mes_activites"), {"region": "MG12"})
        self.assertNotContains(r, self.activite.intitule[:30])

    def test_fiche_affiche_la_localisation(self):
        self.activite.zones.set([self.r11])
        self.client.force_login(self.agmo)
        self.assertContains(self.client.get(reverse("fiche_activite", args=[self.activite.code_tom2pro])), "Analamanga")

    def test_formulaire_enregistre_les_zones(self):
        from activites.forms import ActiviteForm
        from comptes.models import Utilisateur
        admin = Utilisateur.objects.create_user("adm", "a@x.mg", "motdepasse123", doit_changer_mdp=False,
                                                est_admin_eme=True)
        donnees = {}
        for nom, champ in ActiviteForm(instance=self.activite).fields.items():
            v = ActiviteForm(instance=self.activite).initial.get(nom)
            if nom == "zones":
                continue
            donnees[nom] = "" if v is None else getattr(v, "pk", v)
        donnees["zones"] = [self.d.pk, self.r12.pk]
        self.client.force_login(admin)
        r = self.client.post(reverse("modifier_activite", args=[self.activite.code_tom2pro]), donnees)
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        self.assertEqual(set(self.activite.zones.values_list("pcode", flat=True)), {"MG11101", "MG12"})


class CarteTauxTests(BaseActivite):
    """Ch. 5 et 6 : couleur des zones = taux moyen pondéré ; descente en districts ; filtre couleur."""
    def setUp(self):
        super().setUp()
        self.r11 = ZoneAdmin.objects.create(pcode="MG11", niveau=1, nom="Analamanga")
        self.d = ZoneAdmin.objects.create(pcode="MG11101", niveau=2, nom="Tana", parent=self.r11)
        self.activite.zones.set([self.d])
        self.activite.cible, self.activite.resultat_realise = 10, 2  # 20 % -> rouge
        self.activite.save()

    def test_taux_et_couleur_par_region_puis_district(self):
        from tableaux_de_bord.views import calculer, carte_activites
        acts = calculer({})[0]
        r = carte_activites(acts)["regions"]["MG11"]
        self.assertEqual((r["nb"], round(r["taux"], 2), r["couleur"]), (1, 0.2, "rouge"))
        d = carte_activites(acts, "MG11")["districts"]["MG11101"]
        self.assertEqual((d["nb"], d["couleur"]), (1, "rouge"))

    def test_filtre_couleur_et_district(self):
        from tableaux_de_bord.views import calculer
        self.assertEqual(calculer({"couleur": "rouge"})[1]["nombre_activites"], 1)
        self.assertEqual(calculer({"couleur": "vert"})[1]["nombre_activites"], 0)
        self.assertEqual(calculer({"region": "MG11", "district": "MG11101"})[1]["nombre_activites"], 1)
        self.client.force_login(self.agmo)
        d = self.client.get(reverse("api_tableau_de_bord"), {"region": "MG11"}).json()
        self.assertEqual(d["choix"]["district"], [{"valeur": "MG11101", "libelle": "Tana"}])
        self.assertIn("MG11101", d["carte"]["districts"])
