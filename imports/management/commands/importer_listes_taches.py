"""python manage.py importer_listes_taches chemin/Plan-Suivi-SRPS-CS7.xlsx [--simuler]"""
from django.core.management.base import BaseCommand, CommandError

from imports.lecteurs import FormatInvalide
from imports.services import importer_listes_taches


class Command(BaseCommand):
    help = "Importe les types d'activité et leurs étapes depuis la feuille Listes_Taches."

    def add_arguments(self, parser):
        parser.add_argument("fichier")
        parser.add_argument("--simuler", action="store_true", help="Contrôle sans rien enregistrer.")

    def handle(self, fichier, simuler, **_):
        try:
            rapport = importer_listes_taches(fichier, simuler=simuler)
        except FormatInvalide as e:
            raise CommandError(str(e))
        for code, nb in rapport["types"].items():
            self.stdout.write(f"Type {code} : {nb} étapes")
        self.stdout.write(self.style.SUCCESS("Simulation terminée." if simuler else "Import terminé."))
