from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import DemandeCompte, Utilisateur


@admin.register(Utilisateur)
class UtilisateurAdmin(UserAdmin):
    def has_delete_permission(self, request, obj=None):
        # La suppression passe par la fiche e-M&E et ses contrôles d’historique.
        return False

    fieldsets = UserAdmin.fieldsets + (
        ("e-M&E", {"fields": ("telephone", "etat", "est_admin_eme", "est_agmo", "est_responsable_ucp",
                              "entite", "responsable", "doit_changer_mdp", "expiration_mdp_temporaire")}),
    )
    list_display = ("username", "email", "etat", "est_admin_eme", "est_agmo", "est_responsable_ucp", "entite", "responsable")


admin.site.register(DemandeCompte)
