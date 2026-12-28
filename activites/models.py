"""Activités, tâches et saisies soumises à validation.
Remplace les feuilles Suivi_Activités et Suivi_Tâches."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum
from simple_history.models import HistoricalRecords

from referentiels.choix import Delai, EtatSaisie, StatutActivite
from referentiels.models import (
    ElementCout, Entite, EtapeReference, Intervention, Programme, Responsable, TypeActivite,
)

MONTANT = dict(max_digits=14, decimal_places=2)
VALEUR = dict(max_digits=12, decimal_places=2)


class Activite(models.Model):
    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="activites")
    # Identifiants métier repris des fichiers (A et B de Suivi_Activités).
    code_tom2pro = models.CharField(max_length=4)
    code_activite = models.PositiveIntegerField()
    intitule = models.TextField()
    # Classement (D à K).
    intervention = models.ForeignKey(Intervention, on_delete=models.PROTECT, related_name="activites")
    element_cout = models.ForeignKey(ElementCout, on_delete=models.PROTECT, related_name="activites")
    type = models.ForeignKey(TypeActivite, on_delete=models.PROTECT, related_name="activites")
    responsable_pr = models.ForeignKey(Responsable, on_delete=models.PROTECT, related_name="activites")
    entite_agmo = models.ForeignKey(Entite, on_delete=models.PROTECT, related_name="activites_agmo")
    entite_sr = models.ForeignKey(
        Entite, null=True, blank=True, on_delete=models.PROTECT, related_name="activites_sr"
    )
    # Financier (L, M, P). La réalisation cumulée est stockée ici à la reprise ;
    # elle sera ensuite alimentée par l'application budget (GC7).
    budget_pluriannuel = models.DecimalField(**MONTANT, default=Decimal("0"))
    realisation_cumulee = models.DecimalField(**MONTANT, default=Decimal("0"))
    # Ancienne colonne P saisie à la main. Depuis le 28/12/2026 le forecast est calculé
    # (budget restant − engagement) : ce champ n'est plus utilisé, il est gardé pour l'historique.
    forecast_reste = models.DecimalField(
        **MONTANT, null=True, blank=True,
        help_text="Ancien forecast saisi (plus utilisé depuis le 28/12/2026).",
    )
    # Décision UCP du 28/12/2026 : montant engagé (contrats, bons de commande) non encore dépensé,
    # saisi à la main par l'administrateur. Un seul montant par activité.
    engagement = models.DecimalField(
        **MONTANT, default=Decimal("0"),
        help_text="Montant engagé non encore dépensé (USD), saisi par l'administrateur.",
    )
    # Indicateur (Q à W).
    indicateur_processus = models.TextField(blank=True)
    cible_initiale = models.DecimalField(**VALEUR, null=True, blank=True)
    cible = models.DecimalField(**VALEUR, null=True, blank=True)
    resultat_realise = models.DecimalField(**VALEUR, null=True, blank=True)  # vide ≠ 0 (UC10 A4)
    details = models.TextField(blank=True)
    cause_ecarts = models.TextField(blank=True)
    mesure_attenuation = models.TextField(blank=True)
    # Valeurs calculées par ActiviteService et stockées (colonne X + indicateur de délai).
    statut = models.CharField(max_length=20, choices=StatutActivite.choices, default=StatutActivite.NON_DEMARREE)
    delai = models.CharField(max_length=20, choices=Delai.choices, default=Delai.DANS_LE_TEMPS)
    archivee = models.BooleanField(default=False)
    # Localisation (v2) : pays (niveau national), régions, districts ou communes du référentiel OCHA.
    zones = models.ManyToManyField("rma.ZoneAdmin", blank=True, related_name="activites", verbose_name="Localisation")
    history = HistoricalRecords()

    class Meta:
        ordering = ["code_activite"]
        constraints = [
            models.UniqueConstraint(fields=["programme", "code_tom2pro"], name="activite_code_unique"),
        ]

    def __str__(self):
        return f"{self.code_tom2pro} — {self.intitule[:60]}"

    @property
    def localisation(self):
        """Texte court : « National », ou les zones choisies (ex. « Analamanga ; Vakinankaratra »)."""
        zones = sorted(self.zones.all(), key=lambda z: z.pcode)
        if not zones:
            return ""
        return " ; ".join("National" if z.niveau == 0 else z.nom for z in zones)

    @property
    def module(self):
        return self.intervention.module

    @property
    def groupe_cout(self):
        return self.element_cout.groupe

    # Attributs dérivés (« / » du diagramme de classes) — formules d'Excel.
    def taux_absorption(self):
        """Colonne N : M / L. None si le budget est nul."""
        if not self.budget_pluriannuel:
            return None
        return self.realisation_cumulee / self.budget_pluriannuel

    def budget_restant(self):
        """Colonne O : L − M (peut être négatif, jamais ramené à 0)."""
        return self.budget_pluriannuel - self.realisation_cumulee

    def taux_physique(self):
        """Colonne T : S / R. None si la cible est nulle ou si le résultat n'est pas renseigné."""
        if self.resultat_realise is None or not self.cible:
            return None
        return self.resultat_realise / self.cible

    def budget_module(self):
        """Budget pluriannuel de toutes les activités (non archivées) du même module."""
        from django.db.models import Sum
        return Activite.objects.filter(intervention__module_id=self.intervention.module_id, archivee=False) \
            .aggregate(s=Sum("budget_pluriannuel"))["s"] or 0

    def contribution_module(self, budget_module=None):
        """Q4 (16/12/2026) : contribution de l'activité au taux pondéré de son module,
        Pᵢ = (résultat / cible) × budget de l'activité / budget du module. None sans résultat."""
        t = self.taux_physique()
        b = self.budget_module() if budget_module is None else budget_module
        if t is None or not b:
            return None
        return t * self.budget_pluriannuel / b

    def forecast_effectif(self):
        """Forecast clôture (décision UCP du 28/12/2026) : budget restant − engagement."""
        return self.budget_restant() - self.engagement

    def realisation_previsionnelle(self):
        """Feuille Forecast Cloture : M + P."""
        return self.realisation_cumulee + self.forecast_effectif()


class Tache(models.Model):
    activite = models.ForeignKey(Activite, on_delete=models.CASCADE, related_name="taches")
    etape = models.ForeignKey(EtapeReference, on_delete=models.PROTECT, related_name="taches")
    date_prevue = models.DateField(null=True, blank=True)
    date_realisation = models.DateField(null=True, blank=True)
    observation = models.TextField(blank=True)
    history = HistoricalRecords()

    class Meta:
        ordering = ["activite", "etape__ordre"]
        constraints = [models.UniqueConstraint(fields=["activite", "etape"], name="tache_unique")]

    @property
    def code(self):
        return f"{self.activite.code_tom2pro}-{self.etape.code}"

    def retard_jours(self, aujourd_hui=None):
        from datetime import date
        if not self.date_prevue:
            return None
        fin = self.date_realisation or aujourd_hui or date.today()
        return (fin - self.date_prevue).days

    def __str__(self):
        return f"{self.code} {self.etape.libelle}"


class Saisie(models.Model):
    """Modification soumise par un AgMo, en attente de validation (UC12)."""
    activite = models.ForeignKey(Activite, on_delete=models.CASCADE, related_name="saisies")
    tache = models.ForeignKey(Tache, null=True, blank=True, on_delete=models.CASCADE, related_name="saisies")
    champ = models.CharField(max_length=50)
    ancienne_valeur = models.TextField(blank=True)
    nouvelle_valeur = models.TextField(blank=True)
    etat = models.CharField(max_length=20, choices=EtatSaisie.choices, default=EtatSaisie.SOUMISE)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="saisies")
    valideur = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="saisies_validees"
    )
    date_soumission = models.DateTimeField(auto_now_add=True)
    date_decision = models.DateTimeField(null=True, blank=True)
    commentaire_auteur = models.TextField(blank=True)    # ex. motif d'une nouvelle cible
    commentaire_valideur = models.TextField(blank=True)  # obligatoire en cas de renvoi
