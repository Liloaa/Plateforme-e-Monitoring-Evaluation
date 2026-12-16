"""UC01 A1 : à la première connexion, aucun écran n'est accessible avant le
changement du mot de passe temporaire."""
from django.shortcuts import redirect
from django.urls import reverse

# Pages accessibles même quand le changement de mot de passe est obligatoire.
PAGES_AUTORISEES = ("password_change", "password_change_done", "logout", "admin:logout")


class ChangementMotDePasseObligatoireMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self._autorisees = None

    def autorisees(self):
        if self._autorisees is None:
            chemins = set()
            for nom in PAGES_AUTORISEES:
                try:
                    chemins.add(reverse(nom))
                except Exception:
                    pass
            self._autorisees = chemins
        return self._autorisees

    def __call__(self, request):
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and getattr(user, "doit_changer_mdp", False)
            and request.path not in self.autorisees()
            and not request.path.startswith("/static/")
        ):
            if request.path.startswith("/api/"):
                from django.http import JsonResponse
                return JsonResponse({"detail": "Changez d'abord votre mot de passe temporaire."}, status=403)
            return redirect("password_change")
        return self.get_response(request)


class DoubleAuthentificationMiddleware:
    """RG26 : après le mot de passe, aucun écran n'est accessible sans le code de double authentification.
    (Le changement du mot de passe temporaire passe avant : voir le middleware ci-dessus.)"""
    PAGES = ("double_auth", "double_auth_activer", "logout", "admin:logout")

    def __init__(self, get_response):
        self.get_response = get_response
        self._autorisees = None

    def autorisees(self):
        if self._autorisees is None:
            chemins = set()
            for nom in self.PAGES:
                try:
                    chemins.add(reverse(nom))
                except Exception:
                    pass
            self._autorisees = chemins
        return self._autorisees

    def __call__(self, request):
        from django.conf import settings
        from .views import CLE_DOUBLE_AUTH
        user = getattr(request, "user", None)
        if (
            getattr(settings, "DOUBLE_AUTHENTIFICATION", True)
            and user is not None and user.is_authenticated
            and not getattr(user, "doit_changer_mdp", False)
            and not request.session.get(CLE_DOUBLE_AUTH, False)
            and request.path not in self.autorisees()
            and not request.path.startswith("/static/")
        ):
            if request.path.startswith("/api/"):
                from django.http import JsonResponse
                return JsonResponse({"detail": "Double authentification requise."}, status=403)
            return redirect("double_auth")
        return self.get_response(request)
