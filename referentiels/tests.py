"""UC02 — Paramétrage des référentiels."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from activites import services
from activites.tests import BaseActivite
from comptes.models import Utilisateur

from .models import EtapeReference, Intervention, Module, Parametre


class ParametrageTests(BaseActivite):
    def setUp(self):
        self.admin = Utilisateur.objects.create_user("adm", "adm@x.mg", "motdepasse123", est_admin_eme=True,
                                                     doit_changer_mdp=False)
        self.client.force_login(self.admin)

    def test_reserve_a_l_admin(self):
        self.client.force_login(self.resp)
        for url in (reverse("parametrage"), reverse("parametrage_liste", args=["entites"]),
                    reverse("parametrage_types"), reverse("parametrage_parametres")):
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def test_toutes_les_pages_s_affichent(self):
        for cle in ("programmes", "modules", "interventions", "groupes-cout", "elements-cout", "entites", "responsables"):
            self.assertEqual(self.client.get(reverse("parametrage_liste", args=[cle])).status_code, 200, cle)
            self.assertEqual(self.client.get(reverse("parametrage_nouveau", args=[cle])).status_code, 200, cle)
        self.assertEqual(self.client.get(reverse("parametrage_liste", args=["inconnu"])).status_code, 404)

    def test_ajouter_modifier_supprimer_une_entite(self):
        self.client.post(reverse("parametrage_nouveau", args=["entites"]), {"sigle": " DGSan ", "libelle": "Santé"})
        from .models import Entite
        e = Entite.objects.get(sigle="DGSan")
        self.client.post(reverse("parametrage_editer", args=["entites", e.pk]), {"sigle": "DGSAN", "libelle": "x"})
        e.refresh_from_db()
        self.assertEqual(e.sigle, "DGSAN")
        self.client.post(reverse("parametrage_supprimer", args=["entites", e.pk]))
        self.assertFalse(Entite.objects.filter(pk=e.pk).exists())

    def test_doublon_refuse(self):
        r = self.client.post(reverse("parametrage_nouveau", args=["entites"]), {"sigle": "UCP", "libelle": ""})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context["form"].errors)

    def test_valeur_utilisee_non_supprimable(self):
        r = self.client.post(reverse("parametrage_supprimer", args=["entites", self.dsb.pk]), follow=True)
        self.assertContains(r, "encore utilisé")
        self.assertTrue(type(self.dsb).objects.filter(pk=self.dsb.pk).exists())

    def test_intervention_archivee_plus_proposee(self):
        from activites.forms import ActiviteForm
        inter = self.activite.intervention
        nouvelle = Intervention.objects.create(module=inter.module, libelle="Ancienne", archive=True)
        ids = set(ActiviteForm().fields["intervention"].queryset.values_list("pk", flat=True))
        self.assertIn(inter.pk, ids)
        self.assertNotIn(nouvelle.pk, ids)

    def test_dates_programme(self):
        r = self.client.post(reverse("parametrage_nouveau", args=["programmes"]), {
            "code": "X", "libelle": "X", "date_debut": "2026-01-01", "date_fin": "2025-01-01", "devise": "USD"})
        self.assertContains(r, "après la date de début")

    def _etapes_post(self, t, modif=None, ajout=None, suppr=None):
        etapes = list(t.etapes.order_by("ordre"))
        d = {"code": t.code, "libelle": t.libelle, "e-TOTAL_FORMS": len(etapes) + 1,
             "e-INITIAL_FORMS": len(etapes), "e-MIN_NUM_FORMS": 0, "e-MAX_NUM_FORMS": 1000}
        for i, e in enumerate(etapes):
            d.update({f"e-{i}-id": e.pk, f"e-{i}-ordre": e.ordre, f"e-{i}-libelle": e.libelle,
                      f"e-{i}-statut_associe": e.statut_associe})
            if modif and e.ordre in modif:
                d.update({f"e-{i}-{k}": v for k, v in modif[e.ordre].items()})
            if suppr and e.ordre in suppr:
                d[f"e-{i}-DELETE"] = "on"
        n = len(etapes)
        d.update({f"e-{n}-id": "", f"e-{n}-ordre": "", f"e-{n}-libelle": "", f"e-{n}-statut_associe": ""})
        if ajout:
            d.update({f"e-{n}-{k}": v for k, v in ajout.items()})
        return d

    def test_ajout_d_etape_cree_la_tache(self):
        t = self.type_f
        avant = self.activite.taches.count()
        r = self.client.post(reverse("parametrage_type", args=[t.pk]),
                             self._etapes_post(t, ajout={"ordre": 13, "libelle": "Rapport", "statut_associe": "Terminée"}))
        self.assertRedirects(r, reverse("parametrage_types"))
        self.assertEqual(self.activite.taches.count(), avant + 1)

    def test_changer_statut_associe_recalcule(self):
        self.dater(5, date(2025, 3, 1))
        services.recalculer(self.activite)
        self.assertEqual(self.activite.statut, "En cours")
        self.client.post(reverse("parametrage_type", args=[self.type_f.pk]),
                         self._etapes_post(self.type_f, modif={5: {"statut_associe": "Démarrée"}}))
        self.activite.refresh_from_db()
        self.assertEqual(self.activite.statut, "Démarrée")

    def test_permuter_deux_ordres(self):
        t = self.type_f
        r = self.client.post(reverse("parametrage_type", args=[t.pk]),
                             self._etapes_post(t, modif={1: {"ordre": 2}, 2: {"ordre": 1}}))
        self.assertRedirects(r, reverse("parametrage_types"))
        self.assertEqual(t.etapes.get(ordre=1).libelle, "Étape 2")

    def test_ordre_en_double_refuse(self):
        r = self.client.post(reverse("parametrage_type", args=[self.type_f.pk]),
                             self._etapes_post(self.type_f, modif={2: {"ordre": 1}}))
        self.assertContains(r, "en double")

    def test_etape_datee_non_supprimable(self):
        self.dater(3, date(2025, 3, 1))
        r = self.client.post(reverse("parametrage_type", args=[self.type_f.pk]),
                             self._etapes_post(self.type_f, suppr=[3]), follow=True)
        self.assertContains(r, "impossible de la supprimer")
        self.assertTrue(EtapeReference.objects.filter(type=self.type_f, ordre=3).exists())

    def test_etape_sans_date_supprimee_avec_ses_taches(self):
        self.client.post(reverse("parametrage_type", args=[self.type_f.pk]), self._etapes_post(self.type_f, suppr=[11]))
        self.assertFalse(self.activite.taches.filter(etape__ordre=11).exists())

    def test_parametres(self):
        self.client.post(reverse("parametrage_parametres"), {"seuil_ecarts": "80", "delai_attente": "5", "objectif_absorption": "75"})
        self.assertEqual(Parametre.lire(self.prog, Parametre.SEUIL_ECARTS), "80")
        self.assertEqual(Parametre.lire(self.prog, Parametre.DELAI_ATTENTE_ALERTE), "5")
        self.assertEqual(Parametre.lire(self.prog, Parametre.OBJECTIF_ABSORPTION), "75")
        self.client.post(reverse("parametrage_parametres"), {"seuil_ecarts": "100", "delai_attente": "7", "objectif_absorption": "80"})
        self.assertEqual(Parametre.lire(self.prog, Parametre.SEUIL_ECARTS), "100")
        r = self.client.post(reverse("parametrage_parametres"), {"seuil_ecarts": "150", "delai_attente": "7", "objectif_absorption": "80"})
        self.assertEqual(r.status_code, 200)
