"""UC01 A1 : à la première connexion, aucun écran n'est accessible avant le
changement du mot de passe temporaire."""
from django.shortcuts import redirect
from django.urls import NoReverseMatch, reverse


class ChangementMotDePasseObligatoireMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and getattr(user, "doit_changer_mdp", False):
            try:
                cible = reverse("password_change")
            except NoReverseMatch:
                cible = None
            autorises = {cible, reverse("logout") if self._existe("logout") else None}
            if cible and request.path not in autorises and not request.path.startswith("/static/"):
                return redirect(cible)
        return self.get_response(request)

    @staticmethod
    def _existe(nom):
        try:
            reverse(nom)
            return True
        except NoReverseMatch:
            return False
