"""Journal des modifications : qui a changé quoi, quand."""
from datetime import date
from decimal import Decimal

from django.urls import reverse

from activites import services
from activites.tests import BaseActivite
from comptes.models import Utilisateur

from . import historique


class JournalTests(BaseActivite):
    def test_modification_de_tache_dans_la_fiche(self):
        self.client.force_login(self.resp)
        t = self.activite.taches.order_by("etape__ordre").first()
        services.enregistrer_taches(self.resp, self.activite, [(t, {"date_prevue": date(2026, 3, 1),
                                                                    "observation": "Salle réservée"})])
        r = self.client.get(reverse("fiche_activite", args=[self.activite.code_tom2pro]))
        self.assertContains(r, "Historique des modifications")
        lignes = r.context["historique"]
        tache = [l for l in lignes if l["objet"].startswith("Tâche")]
        self.assertTrue(tache)
        self.assertIn(("Date prévue", "—", "01/03/2026"), tache[0]["changements"])

    def test_valeurs_lisibles(self):
        self.activite.realisation_cumulee = Decimal("1234.5")
        self.activite.save()
        l = historique.pour_activite(self.activite)[0]
        champ = dict((c, (a, n)) for c, a, n in l["changements"])
        self.assertEqual(champ["Réalisation cumulée"][1], "1 234,50")

    def test_journal_global_reserve_admin(self):
        self.client.force_login(self.agmo)
        self.assertEqual(self.client.get(reverse("journal_modifications")).status_code, 403)
        admin = Utilisateur.objects.create_user("adm", "a@x.mg", "motdepasse123", est_admin_eme=True, doit_changer_mdp=False)
        self.client.force_login(admin)
        r = self.client.get(reverse("journal_modifications"), {"humains": "0", "source": "activites"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(all(l["objet"].startswith("Activité") for l in r.context["lignes"]))
