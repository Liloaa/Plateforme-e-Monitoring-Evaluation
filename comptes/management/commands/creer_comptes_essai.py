"""python manage.py creer_comptes_essai — crée un AgMo et un Responsable UCP d'essai (développement uniquement)."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from comptes.models import Utilisateur
from referentiels.models import Entite, Responsable

MOT_DE_PASSE = "Essai-eME-2026"


class Command(BaseCommand):
    help = "Crée les comptes d'essai agmo_dplmt (AgMo DGFS/DPLMT) cp_gaslab (Responsable UCP CP GAS-Lab) et lead_gp (Lead GP)."

    def handle(self, **_):
        if not settings.DEBUG:
            raise CommandError("Commande réservée au développement (DEBUG=1).")
        plan_suivi = "importer_plan_suivi"
        recos = "importer_recommandations"
        comptes = [
            ("agmo_dplmt", plan_suivi, {"est_agmo": True, "entite": Entite.objects.filter(sigle="DGFS/DPLMT").first()}),
            ("cp_gaslab", plan_suivi, {"est_responsable_ucp": True,
                                       "responsable": Responsable.objects.filter(code="CP GAS-Lab").first()}),
            # Lead des recommandations (colonne G) : le code GP vient de l'import des recommandations.
            ("lead_gp", recos, {"est_responsable_ucp": True,
                                "responsable": Responsable.objects.filter(code="GP").first()}),
        ]
        for nom, commande, champs in comptes:
            if None in champs.values():
                self.stdout.write(self.style.WARNING(
                    f"{nom} non créé : lancez d'abord « python manage.py {commande} … » puis relancez cette commande."))
                continue
            u, _ = Utilisateur.objects.update_or_create(
                username=nom, defaults={"email": f"{nom}@essai.ucp.mg", "etat": "Actif", "doit_changer_mdp": False, **champs}
            )
            u.set_password(MOT_DE_PASSE)
            u.save()
            self.stdout.write(f"{nom} / {MOT_DE_PASSE}")
        self.stdout.write(self.style.SUCCESS("Comptes d'essai prêts."))
