"""Suivi budgétaire GC7 (remplace le fichier Suivi_budgétaire_GC7_CUMULE).

Décision UCP (14/12/2026) : e-M&E garde les deux réalisations.
- Réalisation cumulée de l'activité (colonne M de Plan-Suivi) : suivi saisi par la UCP.
- Réalisations GC7 par période : comptabilité TOM²PRO (import, correction manuelle possible).
L'écart entre les deux doit être expliqué (colonne « Explication des écarts cumulés »).
"""
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Prefetch, Sum

from activites.services import activites_visibles, est_admin, peut_valider

from .models import LigneBudgetaire, Periode, Realisation

SEUIL_ECART = Decimal("1")  # USD : en dessous, c'est un arrondi


def lignes_visibles(user, programme=None):
    qs = LigneBudgetaire.objects.select_related("activite", "programme").prefetch_related(
        Prefetch("realisations", queryset=Realisation.objects.select_related("periode")))
    if programme:
        qs = qs.filter(programme=programme)
    if est_admin(user):
        return qs
    return qs.filter(activite__in=activites_visibles(user))


def filtres_gc7(params):
    from tableaux_de_bord.views import valeurs
    return {cle: valeurs(params, cle) for cle in ("module", "groupe", "element", "periode")}


def filtrer_lignes_gc7(qs, filtres):
    for cle, champ in (("module", "activite__intervention__module_id"),
                       ("groupe", "activite__element_cout__groupe__code"),
                       ("element", "activite__element_cout__code")):
        if filtres[cle]:
            options = filtres[cle]
            if cle == "module":
                options = [int(v) for v in options if v.isascii() and v.isdecimal()]
            qs = qs.filter(**{f"{champ}__in": options})
    return qs


def selection_lignes(lignes, params):
    """Même sélection pour la liste GC7 et son export Excel."""
    vue = params.get("vue", "")
    texte = params.get("q", "").strip().casefold()
    for ligne in lignes:
        if vue != "toutes" and not ligne_utile(ligne):
            continue
        if vue == "ecarts":
            montant = ecart(ligne)
            if montant is None or abs(montant) <= SEUIL_ECART:
                continue
        if vue == "a_expliquer" and not a_expliquer(ligne):
            continue
        if vue == "sans_activite" and ligne.activite_id:
            continue
        if texte and texte not in ligne.code.casefold() and texte not in ligne.libelle.casefold():
            continue
        yield ligne


def periodes_affichees(periodes, filtres):
    selection = [p for p in periodes if p.code in filtres["periode"]]
    return selection or periodes


def peut_modifier(user, ligne):
    """Corrections et explications : administrateur ou Responsable UCP de l'activité."""
    return est_admin(user) or (ligne.activite_id is not None and peut_valider(user, ligne.activite))


def montants(ligne, periodes):
    par_periode = {r.periode_id: r for r in ligne.realisations.all()}
    return [par_periode.get(p.pk) for p in periodes]


def cumul(ligne):
    return sum((r.montant for r in ligne.realisations.all()), Decimal("0"))


def ecart(ligne):
    """Réalisation e-M&E (Plan-Suivi) − cumul GC7. None si la ligne n'a pas d'activité."""
    if ligne.activite is None:
        return None
    return ligne.activite.realisation_cumulee - cumul(ligne)


def a_expliquer(ligne):
    e = ecart(ligne)
    return e is not None and abs(e) > SEUIL_ECART and not ligne.explication_ecart_cumul.strip()


def ligne_utile(ligne):
    """Les lignes TOM²PRO sans budget ni dépense ni activité sont masquées par défaut."""
    return bool(ligne.activite_id or ligne.budget_reduit or any(r.montant for r in ligne.realisations.all()))


def synthese(lignes, periodes):
    lignes = list(lignes)
    budget = sum((l.budget_reduit for l in lignes), Decimal("0"))
    par_periode = [(p, sum((r.montant for l in lignes for r in l.realisations.all() if r.periode_id == p.pk),
                           Decimal("0"))) for p in periodes]
    gc7 = sum((m for _, m in par_periode), Decimal("0"))
    liees = [l for l in lignes if l.activite_id]
    eme = sum((l.activite.realisation_cumulee for l in liees), Decimal("0"))
    return {
        "budget": budget, "par_periode": par_periode, "cumul_gc7": gc7, "restant": budget - gc7,
        "absorption_gc7": (gc7 / budget) if budget else None,
        "cumul_eme": eme, "ecart": eme - sum((cumul(l) for l in liees), Decimal("0")),
        "nb_ecarts": sum(1 for l in liees if abs(ecart(l)) > SEUIL_ECART),
        "nb_a_expliquer": sum(1 for l in lignes if a_expliquer(l)),
        "nb_corrections": sum(1 for l in lignes for r in l.realisations.all() if r.source == Realisation.SAISIE),
    }


@transaction.atomic
def enregistrer_ligne(user, ligne, montants_saisis, explication_periode, explication_cumul):
    """montants_saisis : {periode: Decimal}. Seuls les montants changés deviennent des corrections manuelles."""
    if not peut_modifier(user, ligne):
        raise PermissionDenied("Seuls l'administrateur et le Responsable UCP de l'activité modifient cette ligne.")
    modifies = 0
    for periode, montant in montants_saisis.items():
        if montant is None:
            raise ValidationError({f"p{periode.pk}": ["Montant obligatoire (0 si aucune dépense)."]})
        r, cree = Realisation.objects.get_or_create(
            ligne=ligne, periode=periode,
            defaults={"montant": montant, "source": Realisation.SAISIE, "saisi_par": user})
        if not cree and r.montant != montant:
            r.montant, r.source, r.saisi_par = montant, Realisation.SAISIE, user
            r.save()
            modifies += 1
        elif cree:
            modifies += 1
    ligne.explication_ecart_periode = (explication_periode or "").strip()
    ligne.explication_ecart_cumul = (explication_cumul or "").strip()
    ligne.save(update_fields=["explication_ecart_periode", "explication_ecart_cumul"])
    return modifies


def rattacher(user, ligne, activite):
    if not est_admin(user):
        raise PermissionDenied("Réservé à l'administrateur.")
    if activite and LigneBudgetaire.objects.filter(activite=activite).exclude(pk=ligne.pk).exists():
        autre = LigneBudgetaire.objects.get(activite=activite)
        raise ValidationError(f"L'activité {activite.code_tom2pro} est déjà reliée à la ligne {autre.code}.")
    ligne.activite = activite
    ligne.note_rattachement = f"Rattachement manuel par {user}." if activite else ""
    ligne.save(update_fields=["activite", "note_rattachement"])


def periodes_du(programme):
    return list(Periode.objects.filter(programme=programme).order_by("date_debut"))


def totaux_par_activite(activites):
    """{activite_id: cumul GC7} pour le tableau de bord."""
    return dict(Realisation.objects.filter(ligne__activite__in=activites)
                .values_list("ligne__activite_id").annotate(t=Sum("montant")))
