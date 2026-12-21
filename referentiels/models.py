"""Référentiels : programmes, classement des activités, coûts, types et étapes,
entités, responsables, paramètres. Remplace Listes_Taches, Calcul et les
colonnes de classement de Suivi_Activités (D à K)."""
from django.db import models
from simple_history.models import HistoricalRecords

from .choix import StatutActivite


class Programme(models.Model):
    code = models.CharField(max_length=20, unique=True)  # ex. « SRPS-CS7 »
    libelle = models.CharField(max_length=200)
    date_debut = models.DateField()
    date_fin = models.DateField()
    devise = models.CharField(max_length=3, default="USD")
    reprise_terminee = models.BooleanField(
        default=False, help_text="Coché après la bascule : la reprise initiale est alors refusée (E4 de UC05)."
    )
    history = HistoricalRecords()

    def __str__(self):
        return self.code


class Module(models.Model):
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="modules")
    libelle = models.CharField(max_length=255)
    archive = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["programme", "libelle"], name="module_unique")]

    def __str__(self):
        return self.libelle


class Intervention(models.Model):
    module = models.ForeignKey(Module, on_delete=models.PROTECT, related_name="interventions")
    libelle = models.CharField(max_length=255)
    archive = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["module", "libelle"], name="intervention_unique")]

    def __str__(self):
        return self.libelle


class GroupeCout(models.Model):
    code = models.CharField(max_length=10, unique=True)  # ex. « TRC »
    numero = models.PositiveSmallIntegerField()
    libelle = models.CharField(max_length=255)

    def __str__(self):
        return f"{self.numero}. {self.libelle} ({self.code})"


class ElementCout(models.Model):
    groupe = models.ForeignKey(GroupeCout, on_delete=models.PROTECT, related_name="elements")
    code = models.CharField(max_length=10, unique=True)  # ex. « 2.1 »
    libelle = models.CharField(max_length=255)

    def __str__(self):
        return f"{self.code} {self.libelle}"


class TypeActivite(models.Model):
    code = models.CharField(max_length=1, unique=True)  # F, S, A, R, C
    libelle = models.CharField(max_length=255)

    def __str__(self):
        return f"{self.code} : {self.libelle}"


class EtapeReference(models.Model):
    type = models.ForeignKey(TypeActivite, on_delete=models.PROTECT, related_name="etapes")
    ordre = models.PositiveSmallIntegerField()
    libelle = models.CharField(max_length=255)
    statut_associe = models.CharField(max_length=20, choices=StatutActivite.choices)
    history = HistoricalRecords()

    class Meta:
        ordering = ["type", "ordre"]
        constraints = [models.UniqueConstraint(fields=["type", "ordre"], name="etape_unique")]

    @property
    def code(self):
        return f"{self.type.code}{self.ordre}"

    def __str__(self):
        return f"{self.code} {self.libelle}"


class Entite(models.Model):
    """Entité de mise en œuvre (colonnes J « Responsable SR » et K « AGMO »)."""
    sigle = models.CharField(max_length=50, unique=True)
    libelle = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return self.sigle


class Responsable(models.Model):
    """Point focal UCP (colonne I) ou lead de recommandation (colonne G)."""
    code = models.CharField(max_length=30, unique=True)
    libelle = models.CharField(max_length=255, blank=True)

    def __str__(self):
        return self.code


class Parametre(models.Model):
    """Paramètres modifiables par l'admin (feuille Calcul + règles RG6, RG7, RG9)."""
    SEUIL_ECARTS = "seuil_ecarts"          # RG6, en pourcentage
    DELAI_ATTENTE_ALERTE = "delai_attente"  # RG9, en jours
    VUE_PUBLIQUE = "vue_publique"  # "1" : tableau de bord public visible sans compte
    OBJECTIF_ABSORPTION = "objectif_absorption"  # en pourcentage : repère des jauges d'absorption (ch. 2.5)
    DEFAUTS = {SEUIL_ECARTS: "100", DELAI_ATTENTE_ALERTE: "7", VUE_PUBLIQUE: "0", OBJECTIF_ABSORPTION: "80"}

    programme = models.ForeignKey(Programme, on_delete=models.CASCADE, related_name="parametres")
    cle = models.CharField(max_length=50)
    valeur = models.CharField(max_length=100)
    history = HistoricalRecords()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["programme", "cle"], name="parametre_unique")]

    @classmethod
    def lire(cls, programme, cle):
        p = cls.objects.filter(programme=programme, cle=cle).first()
        return p.valeur if p else cls.DEFAUTS[cle]
