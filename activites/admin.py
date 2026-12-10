from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import Activite, Saisie, Tache


class TacheInline(admin.TabularInline):
    model = Tache
    extra = 0
    fields = ("etape", "date_prevue", "date_realisation", "observation")


@admin.register(Activite)
class ActiviteAdmin(SimpleHistoryAdmin):
    list_display = ("code_tom2pro", "intitule", "entite_agmo", "responsable_pr", "budget_pluriannuel",
                    "realisation_cumulee", "statut", "delai")
    list_filter = ("statut", "delai", "entite_agmo", "responsable_pr", "type", "intervention__module")
    search_fields = ("code_tom2pro", "intitule")
    inlines = [TacheInline]
    readonly_fields = ("statut", "delai")


@admin.register(Saisie)
class SaisieAdmin(admin.ModelAdmin):
    list_display = ("activite", "champ", "nouvelle_valeur", "etat", "auteur", "date_soumission")
    list_filter = ("etat",)
