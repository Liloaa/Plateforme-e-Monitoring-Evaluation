"""python manage.py executer_taches [--une-fois]

Laisser tourner en permanence (sur le serveur : un service systemd ; sur Windows : une fenêtre de
terminal ou le Planificateur de tâches avec --une-fois toutes les 5 minutes). Exécute les imports RMA
demandés à l'écran et envoie les alertes du lundi à 8 h."""
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from imports import taches


class Command(BaseCommand):
    help = "Exécute les tâches de fond (imports RMA, alertes du lundi)."

    def add_arguments(self, parser):
        parser.add_argument("--une-fois", action="store_true", help="Traite la file puis s'arrête.")
        parser.add_argument("--pause", type=int, default=5, help="Secondes entre deux vérifications.")

    def handle(self, une_fois, pause, **_):
        self.stdout.write("Exécuteur de tâches e-M&E démarré" + (" (une fois)." if une_fois else ". Ctrl+C pour arrêter."))
        while True:
            close_old_connections()
            taches.signaler_activite()
            if taches.planifier():
                self.stdout.write("Alertes du lundi planifiées.")
            for t in list(taches.TacheFond.objects.filter(etat="en_attente").order_by("date_creation")):
                self.stdout.write(f"→ {t.get_type_display()} (n°{t.pk})…")
                taches.signaler_activite()
                if taches.executer(t):
                    t.refresh_from_db()
                    self.stdout.write(f"  {t.get_etat_display()}" + (f" : {t.message}" if t.message else ""))
            if une_fois:
                break
            time.sleep(pause)
