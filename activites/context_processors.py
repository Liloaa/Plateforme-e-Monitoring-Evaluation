"""Compteur « À valider » affiché dans le menu."""
from . import services


def a_valider(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        if request.path == "/compte/connexion/":
            from referentiels.models import Programme
            from tableaux_de_bord.public import est_publie
            return {"vue_publique": est_publie(Programme.objects.order_by("pk").first())}
        return {}
    from django.conf import settings
    acces = not getattr(user, "doit_changer_mdp", False) and (
        not getattr(settings, "DOUBLE_AUTHENTIFICATION", True) or request.session.get("double_auth_ok", False))
    if not acces:
        return {"acces_complet": False}
    from recommandations.services import a_cloturer
    contexte = {"nb_a_cloturer": len(a_cloturer(user)), "acces_complet": True}
    if services.est_admin(user):
        from comptes.models import DemandeCompte
        contexte["nb_demandes"] = DemandeCompte.objects.filter(etat="En attente").count()
    if services.est_admin(user) or user.est_responsable_ucp:
        contexte.update(nb_a_valider=services.saisies_a_valider(user).count(), peut_voir_a_valider=True)
    return contexte
