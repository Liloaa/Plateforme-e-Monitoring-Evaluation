"""Budget GC7 : lignes budgétaires, périodes et réalisations (feuille CUMUL)."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from simple_history.models import HistoricalRecords

from activites.models import Activite
from referentiels.models import Programme

MONTANT = dict(max_digits=14, decimal_places=2)


class Periode(models.Model):
    programme = models.ForeignKey(Programme, on_delete=models.CASCADE, related_name="periodes")
    code = models.CharField(max_length=10)  # A1, A2, A3…
    libelle = models.CharField(max_length=100, blank=True)
    date_debut = models.DateField()
    date_fin = models.DateField()

    class Meta:
        ordering = ["date_debut"]
        constraints = [models.UniqueConstraint(fields=["programme", "code"], name="periode_unique")]

    def __str__(self):
        return self.code


class LigneBudgetaire(models.Model):
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="lignes_budgetaires")
    code = models.CharField(max_length=4)
    libelle = models.TextField()
    budget_reduit = models.DecimalField(**MONTANT, default=Decimal("0"))
    activite = models.OneToOneField(
        Activite, null=True, blank=True, on_delete=models.SET_NULL, related_name="ligne_budgetaire"
    )
    # Comment la ligne a été reliée à l'activité (ex. « N225 -> H225 : même numéro et même budget »).
    note_rattachement = models.CharField(max_length=200, blank=True)
    explication_ecart_periode = models.TextField(blank=True)
    explication_ecart_cumul = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["programme", "code"], name="ligne_unique")]

    def cumul(self):
        """Colonne G : A1 + A2 + A3 + …"""
        return self.realisations.aggregate(t=Sum("montant"))["t"] or Decimal("0")

    def restant(self):
        """Colonne H : budget − cumul."""
        return self.budget_reduit - self.cumul()


class Realisation(models.Model):
    ligne = models.ForeignKey(LigneBudgetaire, on_delete=models.CASCADE, related_name="realisations")
    periode = models.ForeignKey(Periode, on_delete=models.PROTECT, related_name="realisations")
    montant = models.DecimalField(**MONTANT, default=Decimal("0"))
    IMPORT, SAISIE = "import", "saisie"
    source = models.CharField(max_length=10, choices=[(IMPORT, "Import GC7"), (SAISIE, "Correction manuelle")],
                              default=IMPORT)
    saisi_par = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    history = HistoricalRecords()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["ligne", "periode"], name="realisation_unique")]
