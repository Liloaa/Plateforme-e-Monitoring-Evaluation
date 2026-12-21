"""Comptes utilisateurs (UC01 à UC03)."""
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from referentiels.choix import EtatCompte, Role
from referentiels.models import Entite, Responsable


class Utilisateur(AbstractUser):
    email = models.EmailField(unique=True)
    telephone = models.CharField(max_length=20, blank=True)
    etat = models.CharField(max_length=20, choices=EtatCompte.choices, default=EtatCompte.EN_ATTENTE)
    # Les formulaires attribuent un seul rôle à la fois.
    est_admin_eme = models.BooleanField(default=False)
    est_agmo = models.BooleanField(default=False)
    est_responsable_ucp = models.BooleanField(default=False)
    entite = models.ForeignKey(Entite, null=True, blank=True, on_delete=models.PROTECT, related_name="utilisateurs")
    responsable = models.ForeignKey(
        Responsable, null=True, blank=True, on_delete=models.PROTECT, related_name="utilisateurs"
    )
    expiration_mdp_temporaire = models.DateTimeField(null=True, blank=True)
    doit_changer_mdp = models.BooleanField(default=True)
    # Double authentification (TOTP, application Google/Microsoft Authenticator…).
    totp_secret = models.CharField(max_length=64, blank=True)
    codes_secours = models.JSONField(default=list, blank=True)  # empreintes des codes de secours non utilisés
    # RG16 : verrouillage 15 minutes après 5 échecs.
    nb_echecs = models.PositiveSmallIntegerField(default=0)
    verrouille_jusqua = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if len(self.roles) > 1 or (self.is_superuser and (self.est_agmo or self.est_responsable_ucp)):
            raise ValidationError("Un compte ne peut avoir qu’un seul rôle.")

    @property
    def double_auth_active(self):
        return bool(self.totp_secret)

    def est_verrouille(self):
        return bool(self.verrouille_jusqua and self.verrouille_jusqua > timezone.now())

    def mdp_temporaire_expire(self):
        return bool(self.doit_changer_mdp and self.expiration_mdp_temporaire
                    and self.expiration_mdp_temporaire < timezone.now())

    @property
    def roles(self):
        r = []
        if self.est_admin_eme:
            r.append(Role.ADMINISTRATEUR)
        if self.est_agmo:
            r.append(Role.AGMO)
        if self.est_responsable_ucp:
            r.append(Role.RESPONSABLE_UCP)
        return r


class DemandeCompte(models.Model):
    """UC01 : demande de compte, validée ou refusée par l'administrateur."""
    nom = models.CharField(max_length=150)
    prenom = models.CharField(max_length=150, blank=True)
    email = models.EmailField()
    telephone = models.CharField(max_length=20, blank=True)
    fonction = models.CharField(max_length=150, blank=True)
    role_demande = models.CharField(max_length=20, choices=[(Role.AGMO, "AgMo"), (Role.RESPONSABLE_UCP, "Responsable UCP"),
                                                            (Role.ADMINISTRATEUR, "Administrateur")])
    entite = models.ForeignKey(Entite, null=True, blank=True, on_delete=models.PROTECT)
    responsable = models.ForeignKey(Responsable, null=True, blank=True, on_delete=models.PROTECT)
    justification = models.TextField(blank=True)
    date = models.DateTimeField(auto_now_add=True)
    etat = models.CharField(max_length=20, choices=EtatCompte.choices, default=EtatCompte.EN_ATTENTE)
    motif_refus = models.TextField(blank=True)
    traitee_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="demandes_traitees")
    date_traitement = models.DateTimeField(null=True, blank=True)
    compte = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="demande_origine")

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return f"{self.prenom} {self.nom}".strip()
