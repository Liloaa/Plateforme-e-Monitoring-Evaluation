"""python manage.py importer_rma chemin/UCP_SRPS.xlsx [--simuler]"""
from django.core.management.base import BaseCommand, CommandError

from imports.lecteurs import FormatInvalide
from imports.services import ImportRefuse, importer_rma


class Command(BaseCommand):
    help = "Importe les RMA (feuilles « RMA Comm » et « RMA CSB »). Les mois du fichier remplacent ceux en base."

    def add_arguments(self, parser):
        parser.add_argument("fichier")
        parser.add_argument("--simuler", action="store_true", help="Contrôle sans rien enregistrer.")

    def handle(self, fichier, simuler, **_):
        self.stdout.write("Lecture du fichier (peut prendre une minute)…")
        try:
            r = importer_rma(fichier, simuler=simuler)
        except (FormatInvalide, ImportRefuse) as e:
            raise CommandError(str(e))
        for e in r["erreurs"]:
            self.stdout.write(self.style.ERROR(f"{e['feuille']} ligne {e['ligne']} : {e['message']}"))
        if r["erreurs"]:
            raise CommandError("Import annulé : corrigez les erreurs puis recommencez.")
        for niveau, n in r["lignes"].items():
            ps = r["periodes"][niveau]
            self.stdout.write(f"{niveau} : {n} lignes, {len(ps)} mois ({ps[0]} à {ps[-1]})")
        if r.get("avertissement"):
            self.stdout.write(self.style.WARNING(r["avertissement"]))
            for x in r["lignes_ignorees"]:
                self.stdout.write(self.style.WARNING("  " + x))
        if r["communes_non_reconnues"]:
            self.stdout.write(self.style.WARNING(
                f"{r['communes_non_reconnues']} commune(s) non reconnue(s) (sans effet sur régions et districts), ex. : "
                + " ; ".join(r["exemples_communes"][:5])))
        self.stdout.write(self.style.SUCCESS("Simulation terminée, rien n'a été enregistré." if simuler else "Import terminé."))
