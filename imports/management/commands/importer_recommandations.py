"""python manage.py importer_recommandations chemin/Tableau_de_suivi_recommandations.xlsx [--simuler]"""
from django.core.management.base import BaseCommand, CommandError

from imports.lecteurs import FormatInvalide
from imports.services import ImportRefuse, importer_recommandations
from referentiels.models import Programme


class Command(BaseCommand):
    help = "Reprise du Tableau de suivi des recommandations (UC05)."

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
            rapport = importer_recommandations(fichier, programme=prog, simuler=simuler)
        except (ImportRefuse, FormatInvalide) as e:
            raise CommandError(str(e))
        for err in rapport["erreurs"]:
            self.stdout.write(self.style.ERROR(f"{err['feuille']} ligne {err['ligne']} : {err['message']}"))
        if rapport["erreurs"]:
            raise CommandError("Import annulé : corrigez les erreurs dans le fichier puis recommencez.")
        self.stdout.write(f"Évaluation : {rapport['evaluation']}")
        self.stdout.write(f"Recommandations : {rapport['recommandations']} (dont {rapport['creees']} nouvelles), "
                          f"commentaires repris : {rapport['commentaires']}")
        if rapport["leads_crees"]:
            self.stdout.write(self.style.WARNING("Leads ajoutés aux responsables : " + ", ".join(rapport["leads_crees"])))
        self.stdout.write(self.style.SUCCESS("Simulation terminée, rien n'a été enregistré." if simuler else "Import terminé."))
        if not simuler:
            self.stdout.write("Étape suivante : dans e-M&E, choisir les entités liées de chaque recommandation (colonne F).")
