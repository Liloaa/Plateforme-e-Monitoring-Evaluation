"""Évaluations et recommandations (Tableau de suivi CS8)."""
from datetime import date, timedelta

from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

from referentiels.choix import StatutRecommandation, Urgence
from referentiels.models import Entite, Programme, Responsable


class Evaluation(models.Model):
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="evaluations")
    titre = models.CharField(max_length=255)
    date = models.DateField(null=True, blank=True)

    def __str__(self):
        return self.titre


class Axe(models.Model):
    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="axes")
    libelle = models.CharField(max_length=255)

    def __str__(self):
        return self.libelle


class Recommandation(models.Model):
    axe = models.ForeignKey(Axe, on_delete=models.PROTECT, related_name="recommandations")
    numero = models.PositiveSmallIntegerField()
    sous_theme = models.CharField(max_length=255, blank=True)
    constat = models.TextField(blank=True)
    recommandations = models.TextField(blank=True)
    texte_responsables = models.TextField(blank=True)  # colonne F, conservée telle quelle (RG24)
    echeance_texte = models.CharField(max_length=100, blank=True)
    date_indicative = models.DateField(null=True, blank=True)
    statut = models.CharField(
        max_length=20, choices=StatutRecommandation.choices, default=StatutRecommandation.NON_DEMARRE
    )
    date_cloture = models.DateField(null=True, blank=True)
    lead = models.ForeignKey(Responsable, on_delete=models.PROTECT, related_name="recommandations_lead")
    responsables_lies = models.ManyToManyField(Responsable, blank=True, related_name="recommandations")
    entites_liees = models.ManyToManyField(Entite, blank=True, related_name="recommandations")
    archivee = models.BooleanField(default=False)
    history = HistoricalRecords()

    class Meta:
        ordering = ["numero"]
        constraints = [models.UniqueConstraint(fields=["axe", "numero"], name="reco_unique")]

    def jours_restants(self, aujourd_hui=None):
        if not self.date_indicative:
            return None
        return (self.date_indicative - (aujourd_hui or date.today())).days

    def urgence(self, aujourd_hui=None):
        """RG14. Une recommandation réalisée n'a plus d'urgence."""
        if self.statut == StatutRecommandation.REALISE:
            return None
        aujourd_hui = aujourd_hui or date.today()
        if not self.date_indicative:
            return Urgence.CONTINU
        if self.date_indicative < aujourd_hui:
            return Urgence.EN_RETARD
        if self.date_indicative <= aujourd_hui + timedelta(days=30):
            return Urgence.URGENT
        return Urgence.A_VENIR


class SuiviRecommandation(models.Model):
    recommandation = models.ForeignKey(Recommandation, on_delete=models.CASCADE, related_name="suivis")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    date = models.DateTimeField(auto_now_add=True)
    statut = models.CharField(max_length=20, choices=StatutRecommandation.choices, blank=True)
    commentaire = models.TextField()
    proposition_cloture = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date"]
