"""Journal des modifications : qui a changé quoi, quand (cahier des charges, « Analyse » v1).

Les données viennent de django-simple-history (une copie de chaque version enregistrée). Ce module
compare chaque version à la précédente et produit des lignes lisibles : champ, ancienne et nouvelle valeur.
"""
from datetime import date, datetime
from decimal import Decimal

from django.utils import timezone

# Champs techniques ou recalculés à chaque enregistrement : pas d'intérêt dans le journal.
IGNORES = {"id", "history_id", "history_date", "history_change_reason", "history_type", "history_user",
           "codes_secours", "totp_secret"}

LIBELLES = {
    "code_tom2pro": "Code TOM²PRO", "code_activite": "Code activité", "intitule": "Intitulé", "intervention": "Intervention",
    "element_cout": "Élément de coût", "type": "Type", "responsable_pr": "Responsable UCP", "entite_agmo": "AGMO",
    "entite_sr": "Responsable SR", "budget_pluriannuel": "Budget pluriannuel", "realisation_cumulee": "Réalisation cumulée",
    "forecast_reste": "Forecast", "engagement": "Engagement", "indicateur_processus": "Indicateur", "cible_initiale": "Cible initiale", "cible": "Cible",
    "resultat_realise": "Résultat réalisé", "details": "Détails", "cause_ecarts": "Cause des écarts",
    "mesure_attenuation": "Mesure d'atténuation", "statut": "Statut", "delai": "Délai", "archivee": "Archivée",
    "date_prevue": "Date prévue", "date_realisation": "Date de réalisation", "observation": "Observation",
    "etape": "Étape", "activite": "Activité", "montant": "Montant", "source": "Source", "periode": "Période",
    "budget_reduit": "Budget réduit", "explication_ecart_periode": "Explication (période)",
    "explication_ecart_cumul": "Explication (cumul)", "date_indicative": "Date indicative", "lead": "Lead",
    "date_cloture": "Date de clôture", "valeur": "Valeur", "libelle": "Libellé", "ordre": "Ordre",
    "statut_associe": "Statut associé", "sous_theme": "Sous-thème", "recommandations": "Recommandations",
    "saisi_par": "Saisi par", "note_rattachement": "Rattachement",
}

TYPES = {"+": "Création", "~": "Modification", "-": "Suppression"}


def _texte(champ_modele, valeur, cache):
    if valeur in (None, ""):
        return "—"
    if champ_modele is not None and champ_modele.is_relation and champ_modele.related_model is not None:
        cle = (champ_modele.related_model, valeur)
        if cle not in cache:
            obj = champ_modele.related_model._default_manager.filter(pk=valeur).first()
            cache[cle] = str(obj) if obj else f"n°{valeur}"
        return cache[cle]
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    if isinstance(valeur, Decimal):
        return f"{valeur:,.2f}".replace(",", " ").replace(".", ",")
    if isinstance(valeur, datetime):
        return timezone.localtime(valeur).strftime("%d/%m/%Y %H:%M") if timezone.is_aware(valeur) else valeur.strftime("%d/%m/%Y %H:%M")
    if isinstance(valeur, date):
        return valeur.strftime("%d/%m/%Y")
    texte = str(valeur)
    return texte if len(texte) <= 140 else texte[:137] + "…"


def _objet(h):
    """Libellé de l'objet concerné par une version (ex. « Activité N077 », « Tâche N077 · F3 »)."""
    nom = h.instance._meta.model_name
    try:
        if nom == "activite":
            return f"Activité {h.code_tom2pro}"
        if nom == "tache":
            return f"Tâche {h.activite.code_tom2pro} · {h.etape.code}"
        if nom == "realisation":
            return f"GC7 {h.ligne.code} · {h.periode.code}"
        if nom == "lignebudgetaire":
            return f"GC7 {h.code}"
        if nom == "recommandation":
            return f"Recommandation n°{h.numero}"
        if nom == "parametre":
            noms = {"seuil_ecarts": "seuil des écarts", "delai_attente_alerte": "délai d'alerte",
                    "vue_publique": "tableau de bord public"}
            return f"Paramètre « {noms.get(h.cle, h.cle)} »"
        if nom == "etapereference":
            return f"Étape {h.type.code}{h.ordre} « {h.libelle} »"
    except Exception:
        pass
    return f"{h.instance._meta.verbose_name.capitalize()} « {h.instance} »"


def lignes(historiques, cache=None):
    """historiques : versions (history) triées de la plus récente à la plus ancienne.
    Renvoie une liste de dicts : date, auteur, objet, type, changements [(champ, avant, après)]."""
    cache = {} if cache is None else cache
    out = []
    for h in historiques:
        modele = h.instance._meta.model
        changements = []
        if h.history_type == "~":
            prec = h.prev_record
            if prec is not None:
                diffs = [(c.field, c.old, c.new) for c in h.diff_against(prec).changes]
            else:
                # Objet créé sans historique (import en bloc) : on montre les valeurs renseignées.
                diffs = [(f.attname, None, getattr(h, f.attname, None)) for f in modele._meta.concrete_fields
                         if f.attname not in IGNORES and f.name not in ("activite", "etape")
                         and getattr(h, f.attname, None) not in (None, "")]
            for nom, avant, apres in diffs:
                nom_champ = nom[:-3] if nom.endswith("_id") else nom
                if nom_champ in IGNORES:
                    continue
                try:
                    champ = modele._meta.get_field(nom_champ)
                except Exception:
                    champ = None
                changements.append((LIBELLES.get(nom_champ, nom_champ.replace("_", " ").capitalize()),
                                    _texte(champ, avant, cache), _texte(champ, apres, cache)))
            if not changements:
                continue
        out.append({
            "date": h.history_date, "auteur": h.history_user, "objet": _objet(h),
            "type": TYPES.get(h.history_type, h.history_type), "changements": changements,
        })
    return out


def pour_activite(activite, limite=40):
    """Modifications de l'activité et de ses tâches, les plus récentes d'abord."""
    from activites.models import Activite, Tache
    versions = list(Activite.history.filter(id=activite.pk).select_related("history_user").order_by("-history_date")[:limite]) \
        + list(Tache.history.filter(activite_id=activite.pk).select_related("history_user").order_by("-history_date")[:limite * 2])
    versions.sort(key=lambda h: h.history_date, reverse=True)
    return lignes(versions)[:limite]


def sources():
    """Tables suivies, pour le journal global : (clé, libellé, modèle)."""
    from activites.models import Activite, Tache
    from budget.models import LigneBudgetaire, Realisation
    from recommandations.models import Recommandation
    from referentiels.models import EtapeReference, Parametre, Programme
    return [("activites", "Activités", Activite), ("taches", "Tâches", Tache),
            ("budget", "Lignes GC7", LigneBudgetaire), ("montants", "Montants GC7", Realisation),
            ("recommandations", "Recommandations", Recommandation), ("etapes", "Étapes (paramétrage)", EtapeReference),
            ("parametres", "Paramètres", Parametre), ("programmes", "Programmes", Programme)]
