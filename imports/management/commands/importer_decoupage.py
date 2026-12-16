"""python manage.py importer_decoupage chemin/mdg_admin_boundaries.xlsx"""
from django.core.management.base import BaseCommand, CommandError

from imports.lecteurs import FormatInvalide
from imports.services import importer_decoupage


class Command(BaseCommand):
    help = "Importe le découpage administratif OCHA (pays, 24 régions, districts, communes, fokontany, coordonnées)."

    def add_arguments(self, parser):
        parser.add_argument("fichier")

    def handle(self, fichier, **_):
        try:
            r = importer_decoupage(fichier)
        except FormatInvalide as e:
            raise CommandError(str(e))
        z = r["zones"]
        self.stdout.write(f"Pays : {z[0]}, régions : {z[1]}, districts : {z[2]}, communes : {z[3]}, fokontany : {z[4]}")
        if r["sans_coordonnees"]:
            self.stdout.write(self.style.WARNING(f"{r['sans_coordonnees']} région(s)/district(s) sans coordonnées."))
        self.stdout.write(self.style.SUCCESS("Import terminé."))
