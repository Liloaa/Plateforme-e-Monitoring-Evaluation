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

    def avancement(self):
        """(sous-actions réalisées, total) ; (0, 0) sans sous-action."""
        sa = list(self.sous_actions.all())
        return sum(1 for x in sa if x.statut == StatutRecommandation.REALISE), len(sa)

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
    # Vide pour un commentaire repris de la colonne M du fichier Excel.
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    date = models.DateTimeField(auto_now_add=True)
    statut = models.CharField(max_length=20, choices=StatutRecommandation.choices, blank=True)
    commentaire = models.TextField()
    proposition_cloture = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date"]


class SousAction(models.Model):
    """V2 (RG33) : découpage d'une recommandation en actions concrètes, chacune avec son porteur et son échéance.

    Le Lead (ou l'administrateur) crée, modifie et supprime les sous-actions. Le porteur (Responsable UCP
    ou AgMo de l'entité) met à jour l'avancement de la sienne. Chaque changement d'avancement est tracé
    dans l'historique du suivi de la recommandation."""
    recommandation = models.ForeignKey(Recommandation, on_delete=models.CASCADE, related_name="sous_actions")
    ordre = models.PositiveSmallIntegerField(default=1)
    libelle = models.CharField(max_length=300)
    responsable = models.ForeignKey(Responsable, null=True, blank=True, on_delete=models.PROTECT, related_name="sous_actions")
    entite = models.ForeignKey(Entite, null=True, blank=True, on_delete=models.PROTECT, related_name="sous_actions")
    date_prevue = models.DateField(null=True, blank=True)
    statut = models.CharField(max_length=20, choices=StatutRecommandation.choices, default=StatutRecommandation.NON_DEMARRE)
    date_realisation = models.DateField(null=True, blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ["recommandation", "ordre", "pk"]

    def __str__(self):
        return f"{self.recommandation.numero}.{self.ordre} {self.libelle[:60]}"

    @property
    def porteur(self):
        return " / ".join(str(x) for x in (self.responsable, self.entite) if x) or "Lead"

    def en_retard(self, aujourd_hui=None):
        return bool(self.date_prevue and self.statut != StatutRecommandation.REALISE
                    and self.date_prevue < (aujourd_hui or date.today()))


def _chemin_piece(instance, nom):
    """Nom de fichier sans risque sur le disque ; le nom d'origine est gardé à part pour le téléchargement."""
    import uuid
    from pathlib import Path
    return f"pieces/{date.today():%Y/%m}/{uuid.uuid4().hex}{Path(nom).suffix.lower()}"


class PieceJointe(models.Model):
    """V2 (RG34) : pièce justificative d'une recommandation (ou d'une de ses sous-actions)."""
    recommandation = models.ForeignKey(Recommandation, on_delete=models.CASCADE, related_name="pieces")
    sous_action = models.ForeignKey(SousAction, null=True, blank=True, on_delete=models.SET_NULL, related_name="pieces")
    fichier = models.FileField(upload_to=_chemin_piece)
    nom_original = models.CharField(max_length=255)
    taille = models.PositiveIntegerField(default=0)
    description = models.CharField(max_length=255, blank=True)
    deposee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return self.nom_original

    @property
    def taille_lisible(self):
        t = self.taille
        return f"{t / 1048576:.1f} Mo".replace(".", ",") if t >= 1048576 else f"{max(1, round(t / 1024))} Ko"
