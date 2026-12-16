"""Journal de sécurité : connexions, échecs, verrouillages, actions sur les comptes."""
from django.conf import settings
from django.db import models


class Evenement(models.Model):
    CONNEXION = "connexion"
    ECHEC = "echec"
    VERROUILLAGE = "verrouillage"
    ECHEC_CODE = "echec_code"
    DOUBLE_AUTH = "double_auth"
    DECONNEXION = "deconnexion"
    COMPTE = "compte"
    TYPES = [
        (CONNEXION, "Connexion réussie"), (ECHEC, "Mot de passe incorrect"), (VERROUILLAGE, "Compte verrouillé"),
        (ECHEC_CODE, "Code de double authentification incorrect"), (DOUBLE_AUTH, "Double authentification"),
        (DECONNEXION, "Déconnexion"), (COMPTE, "Action sur un compte"),
    ]
    date = models.DateTimeField(auto_now_add=True)
    type = models.CharField(max_length=20, choices=TYPES)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="evenements")
    identifiant = models.CharField(max_length=150, blank=True)  # tel que saisi
    acteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+")
    adresse_ip = models.GenericIPAddressField(null=True, blank=True)
    detail = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-date"]


def noter(type_, request=None, utilisateur=None, identifiant="", acteur=None, detail=""):
    ip = None
    if request is not None:
        ip = (request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
              or request.META.get("REMOTE_ADDR")) or None
    return Evenement.objects.create(type=type_, utilisateur=utilisateur, identifiant=identifiant[:150],
                                    acteur=acteur, adresse_ip=ip, detail=detail[:255])
