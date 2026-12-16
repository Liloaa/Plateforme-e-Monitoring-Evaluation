"""python manage.py importer_gc7 chemin/Suivi_budgetaire_GC7.xls [--simuler]"""
from django.core.management.base import BaseCommand, CommandError

from imports.lecteurs import FormatInvalide
from imports.services import ImportRefuse, importer_gc7
from referentiels.models import Programme


class Command(BaseCommand):
    help = "Importe le Suivi budgétaire GC7 (feuille CUMUL) : budget réduit et réalisations par période."

    def add_arguments(self, parser):
        parser.add_argument("fichier")
        parser.add_argument("--programme", help="Code du programme (par défaut : le premier).")
        parser.add_argument("--simuler", action="store_true", help="Contrôle sans rien enregistrer.")

    def handle(self, fichier, programme, simuler, **_):
        prog = None
        if programme:
            prog = Programme.objects.filter(code=programme).first()
            if prog is None:
                raise CommandError(f"Programme {programme} inconnu.")
        try:
            r = importer_gc7(fichier, programme=prog, simuler=simuler)
        except (ImportRefuse, FormatInvalide) as e:
            raise CommandError(str(e))
        for e in r["erreurs"]:
            self.stdout.write(self.style.ERROR(f"Ligne {e['ligne']} : {e['message']}"))
        if r["erreurs"]:
            raise CommandError("Import annulé : corrigez le fichier puis recommencez.")
        self.stdout.write(f"Périodes : {', '.join(r['periodes'])}"
                          + (f" (nouvelles : {', '.join(r['periodes_creees'])})" if r["periodes_creees"] else ""))
        self.stdout.write(f"Lignes : {r['lignes']} (dont {r['lignes_creees']} nouvelles), montants modifiés : {r['montants_modifies']}")
        self.stdout.write(f"Total budget : {r['total_budget']} USD — total réalisé GC7 : {r['total_cumul']} USD")
        for titre, cle in (("Rattachements", "rattachements"), ("Avertissements", "avertissements"),
                           ("Écarts de budget", "ecarts_budget"), ("Corrections manuelles remplacées", "corrections_remplacees")):
            for x in r[cle]:
                self.stdout.write(self.style.WARNING(f"{titre} : {x}"))
        if r["sans_activite"]:
            self.stdout.write(self.style.WARNING("Lignes avec montants mais sans activité : " + ", ".join(r["sans_activite"])))
        if r["activites_sans_ligne"]:
            self.stdout.write(self.style.WARNING("Activités sans ligne GC7 : " + ", ".join(r["activites_sans_ligne"])))
        self.stdout.write(self.style.SUCCESS("Simulation terminée, rien n'a été enregistré." if simuler else "Import terminé."))
