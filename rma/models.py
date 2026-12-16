"""Découpage administratif et rapports RMA."""
from django.db import models


class ZoneAdmin(models.Model):
    NIVEAUX = [(0, "Pays"), (1, "Région"), (2, "District"), (3, "Commune"), (4, "Fokontany")]
    pcode = models.CharField(max_length=20, unique=True)  # fokontany : 13 caractères (cahier des charges : 20)
    niveau = models.PositiveSmallIntegerField(choices=NIVEAUX)
    nom = models.CharField(max_length=150)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="enfants")
    x = models.FloatField(null=True, blank=True)
    y = models.FloatField(null=True, blank=True)

    def __str__(self):
        return f"{self.nom} ({self.pcode})"


class AliasLieu(models.Model):
    """Nom de lieu des RMA rattaché à un pcode (UC05 A1)."""
    nom_source = models.CharField(max_length=150)
    niveau = models.PositiveSmallIntegerField(choices=ZoneAdmin.NIVEAUX)
    district = models.ForeignKey(ZoneAdmin, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    zone = models.ForeignKey(ZoneAdmin, on_delete=models.CASCADE, related_name="alias")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["nom_source", "niveau", "district"], name="alias_unique")
        ]


class RapportRMA(models.Model):
    NIVEAUX = [("communautaire", "Communautaire"), ("csb", "Formation sanitaire")]
    niveau = models.CharField(max_length=15, choices=NIVEAUX)
    uid_source = models.CharField(max_length=20)
    nom_structure = models.CharField(max_length=150)  # fokontany (communautaire) ou formation sanitaire
    commune = models.CharField(max_length=150, blank=True)  # nom tel que dans le fichier
    rattachement = models.CharField(max_length=150, blank=True)  # CSB de rattachement (communautaire)
    type_structure = models.CharField(max_length=10, blank=True)  # CSB, FSBP
    periode = models.CharField(max_length=6)  # AAAAMM
    # La région n'est jamais stockée : elle se déduit du district (RG11).
    district = models.ForeignKey(ZoneAdmin, on_delete=models.PROTECT, related_name="rapports_rma")
    # Commune du découpage officiel quand le nom du fichier a été reconnu (sinon vide).
    zone = models.ForeignKey(ZoneAdmin, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    attendu = models.PositiveSmallIntegerField()
    recu = models.PositiveSmallIntegerField()
    a_temps = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["uid_source", "periode", "niveau"], name="rma_unique"),
            models.CheckConstraint(condition=models.Q(recu__lte=models.F("attendu")), name="rma_recu_le_attendu"),
            models.CheckConstraint(condition=models.Q(a_temps__lte=models.F("recu")), name="rma_atemps_le_recu"),
        ]
        indexes = [models.Index(fields=["periode", "district"])]
