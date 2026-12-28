"""Filtres d'affichage : pourcentages, couleurs (RG7), badges de statut et de délai."""
from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def pourcent(valeur, decimales=1):
    if valeur is None:
        return "—"
    return f"{Decimal(valeur) * 100:.{int(decimales)}f} %".replace(".", ",")


@register.filter
def montant(valeur):
    if valeur is None:
        return "—"
    return f"{Decimal(valeur):,.2f}".replace(",", "\u00a0").replace(".", ",")


@register.filter
def couleur_taux(valeur):
    """RG7, couleurs officielles du cahier des charges (ch. 8) : rouge #FF0000 < 30 %, jaune #FFC000 30–60 %,
    bleu #0070C0 60–95 %, vert #00B050 > 95 %. Renvoie le suffixe des classes CSS de base.html
    (text-bg-taux-…, text-taux-…, bg-taux-…)."""
    if valeur is None:
        return "secondary"
    v = Decimal(valeur)
    if v < Decimal("0.30"):
        return "taux-rouge"
    if v < Decimal("0.60"):
        return "taux-jaune"
    if v <= Decimal("0.95"):
        return "taux-bleu"
    return "taux-vert"


COULEURS_STATUT = {
    "Non démarrée": "secondary", "Initiée": "info", "Démarrée": "info",
    "En cours": "primary", "Terminée": "success", "Abandonnée": "dark",
}


@register.filter
def couleur_statut(statut):
    return COULEURS_STATUT.get(statut, "secondary")


@register.filter
def couleur_delai(delai):
    return {"En retard": "danger", "Dans le temps": "success"}.get(delai, "secondary")


@register.filter
def couleur_absorption(valeur):
    """Comme RG7, mais un budget dépassé (> 100 %) est signalé en rouge."""
    if valeur is not None and Decimal(valeur) > 1:
        return "taux-rouge"
    return couleur_taux(valeur)


@register.filter
def cle(dictionnaire, cle):
    """{{ dico|cle:valeur }} : lecture d'un dictionnaire dans un template."""
    return dictionnaire.get(cle, "")


@register.filter
def valeur_saisie(texte, champ):
    """Affiche la valeur d'une saisie : date en jj/mm/aaaa, nombre sans « .00 »."""
    if texte in (None, ""):
        return "(vide)"
    if champ in ("date_prevue", "date_realisation"):
        try:
            a, m, j = texte.split("-")
            return f"{j}/{m}/{a}"
        except ValueError:
            return texte
    if champ in ("realisation_cumulee", "forecast_reste", "engagement"):
        try:
            return montant(Decimal(texte)) + " USD"
        except Exception:
            return texte
    if champ in ("cible", "resultat_realise"):
        try:
            d = Decimal(texte)
            return str(int(d)) if d == int(d) else str(d.normalize()).replace(".", ",")
        except Exception:
            return texte
    return texte


@register.filter
def couleur_reco(valeur):
    """Statut ou urgence d'une recommandation."""
    return {
        "Non démarré": "secondary", "En cours": "primary", "Réalisé": "success", "En retard": "danger",
        "Reporté": "dark", "Urgent (≤30j)": "warning", "À venir": "info",
        "Continu / Sans échéance": "light", "Réalisé (sans urgence)": "success",
    }.get(valeur, "secondary")


@register.filter
def intcomma_fr(valeur):
    """12 345 (séparateur de milliers insécable)."""
    if valeur is None:
        return "—"
    return f"{int(valeur):,}".replace(",", "\u00a0")
