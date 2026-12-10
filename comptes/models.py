"""Comptes utilisateurs (UC01 à UC03)."""
from django.contrib.auth.models import AbstractUser
from django.db import models

from referentiels.choix import EtatCompte, Role
from referentiels.models import Entite, Responsable


class Utilisateur(AbstractUser):
    email = models.EmailField(unique=True)
    telephone = models.CharField(max_length=20, blank=True)
    etat = models.CharField(max_length=20, choices=EtatCompte.choices, default=EtatCompte.EN_ATTENTE)
    # Un utilisateur peut cumuler plusieurs rôles (ex. AgMo de l'entité UCP et Responsable UCP).
    est_admin_eme = models.BooleanField(default=False)
    est_agmo = models.BooleanField(default=False)
    est_responsable_ucp = models.BooleanField(default=False)
    entite = models.ForeignKey(Entite, null=True, blank=True, on_delete=models.PROTECT, related_name="utilisateurs")
    responsable = models.ForeignKey(
        Responsable, null=True, blank=True, on_delete=models.PROTECT, related_name="utilisateurs"
    )
    expiration_mdp_temporaire = models.DateTimeField(null=True, blank=True)
    doit_changer_mdp = models.BooleanField(default=True)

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
    nom = models.CharField(max_length=150)
    email = models.EmailField()
    telephone = models.CharField(max_length=20, blank=True)
    role_demande = models.CharField(max_length=20, choices=[(Role.AGMO, "AgMo"), (Role.RESPONSABLE_UCP, "Responsable UCP")])
    entite = models.ForeignKey(Entite, null=True, blank=True, on_delete=models.PROTECT)
    responsable = models.ForeignKey(Responsable, null=True, blank=True, on_delete=models.PROTECT)
    date = models.DateTimeField(auto_now_add=True)
    etat = models.CharField(max_length=20, choices=EtatCompte.choices, default=EtatCompte.EN_ATTENTE)
    motif_refus = models.TextField(blank=True)
