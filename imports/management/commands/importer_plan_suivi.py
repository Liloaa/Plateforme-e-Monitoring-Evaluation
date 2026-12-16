"""python manage.py importer_plan_suivi chemin/Plan-Suivi-SRPS-CS7.xlsx [--simuler]"""
from django.core.management.base import BaseCommand, CommandError

from imports.lecteurs import FormatInvalide
from imports.services import ImportRefuse, importer_plan_suivi


class Command(BaseCommand):
    help = "Reprise initiale des activités et des tâches depuis Plan-Suivi-SRPS-CS7 (UC05)."

    def add_arguments(self, parser):
        parser.add_argument("fichier")
        parser.add_argument("--simuler", action="store_true", help="Contrôle sans rien enregistrer.")

    def handle(self, fichier, simuler, **_):
        try:
            rapport = importer_plan_suivi(fichier, simuler=simuler)
        except (ImportRefuse, FormatInvalide) as e:
            raise CommandError(str(e))
        for err in rapport["erreurs"]:
            self.stdout.write(self.style.ERROR(f"{err['feuille']} ligne {err['ligne']} : {err['message']}"))
        self.stdout.write(f"Activités : {rapport['activites']}  Tâches : {rapport['taches']}")
        for d in rapport["statuts_differents"]:
            self.stdout.write(self.style.WARNING(f"Statut différent pour {d['code']} : Excel {d['excel']}, e-M&E {d['eme']}"))
        if rapport["erreurs"]:
            raise CommandError("Import annulé : corrigez les erreurs dans le fichier puis recommencez.")
        self.stdout.write(self.style.SUCCESS("Simulation terminée, rien n'a été enregistré." if simuler else "Import terminé."))
