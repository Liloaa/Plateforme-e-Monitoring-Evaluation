"""Accès de secours, quand l'administrateur lui-même a perdu son mot de passe ou son téléphone.

    python manage.py secours_compte prenom.nom                 # nouveau mot de passe temporaire (72 h)
    python manage.py secours_compte prenom.nom --double-auth   # en plus : nouveau QR code à scanner
    docker compose exec web python manage.py secours_compte prenom.nom

La commande ne s'exécute que sur la machine qui héberge e-M&E : il faut y avoir accès, ce qui remplace la
validation par un autre administrateur. Le compte est aussi déverrouillé, et l'action est notée dans le
journal de sécurité. Le mot de passe s'affiche une seule fois et doit être changé à la première connexion.
"""
from django.core.management.base import BaseCommand, CommandError

from comptes import securite
from comptes.models import Utilisateur
from journal.models import Evenement, noter


class Command(BaseCommand):
    help = "Accès de secours : mot de passe temporaire (et double authentification) pour un compte, administrateur compris."

    def add_arguments(self, parser):
        parser.add_argument("identifiant", nargs="?", help="Identifiant du compte (prénom.nom). Vide : liste les administrateurs.")
        parser.add_argument("--double-auth", action="store_true",
                            help="Réinitialise aussi la double authentification (téléphone perdu ou changé).")

    def handle(self, identifiant=None, double_auth=False, **options):
        if not identifiant:
            admins = Utilisateur.objects.filter(is_active=True).filter(est_admin_eme=True) | \
                Utilisateur.objects.filter(is_active=True, is_superuser=True)
            self.stdout.write("Comptes administrateurs actifs :")
            for u in admins.distinct().order_by("username"):
                self.stdout.write(f"  {u.username}  ({u.get_full_name() or 'sans nom'}, {u.email or 'sans e-mail'})")
            self.stdout.write("Relancez avec l'identifiant : python manage.py secours_compte <identifiant>")
            return
        try:
            user = Utilisateur.objects.get(username=identifiant)
        except Utilisateur.DoesNotExist:
            raise CommandError(f"Aucun compte « {identifiant} ». Lancez la commande sans identifiant pour voir les administrateurs.")
        if not user.is_active:
            raise CommandError(f"Le compte « {identifiant} » est désactivé.")

        mdp = securite.generer_mdp_temporaire(user)
        securite.definir_mdp_temporaire(user, mdp)
        champs = ["password", "doit_changer_mdp", "expiration_mdp_temporaire"]
        if double_auth:
            user.totp_secret, user.codes_secours = "", []
            champs += ["totp_secret", "codes_secours"]
        user.save(update_fields=champs)
        securite.remettre_a_zero(user)
        noter(Evenement.COMPTE, utilisateur=user, identifiant=user.username,
              detail="Accès de secours (commande serveur)" + (" + double authentification" if double_auth else ""))

        self.stdout.write(self.style.SUCCESS(f"Compte {user.username} débloqué."))
        self.stdout.write(f"Mot de passe temporaire (valable 72 heures) : {mdp}")
        self.stdout.write("À la connexion, e-M&E demandera de le remplacer par un mot de passe personnel.")
        if double_auth:
            self.stdout.write("La double authentification est réinitialisée : un nouveau QR code sera affiché à la connexion.")
        else:
            self.stdout.write("La double authentification est conservée (code du téléphone ou code de secours). "
                              "Téléphone perdu : relancez avec --double-auth.")
