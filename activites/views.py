"""Écrans AgMo et Responsable UCP : accueil, Mes activités, fiche activité.

Les vues ne font pas de calcul : elles contrôlent l'accès, lisent les formulaires
et appellent activites/services.py (architecture en couches)."""
from collections import Counter
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from referentiels.choix import Delai, StatutActivite
from referentiels.models import Module

from . import services
from .forms import FinancierForm, IndicateurForm, TacheFormSet
from .models import Activite


@login_required
def accueil(request):
    return redirect("tableau_de_bord")


def filtrer_activites(request, base):
    """Filtres de « Mes activités » (aussi utilisés par l'export Excel : on exporte ce qu'on voit).
    Chaque filtre accepte plusieurs valeurs (cahier des charges, ch. 6)."""
    from tableaux_de_bord.views import filtrer, filtrer_couleur, valeurs
    qs = base
    q = request.GET.get("q", "").strip()
    statut, delai, module = valeurs(request.GET, "statut"), valeurs(request.GET, "delai"), valeurs(request.GET, "module")
    if q:
        qs = qs.filter(Q(code_tom2pro__icontains=q) | Q(intitule__icontains=q))
    if delai:
        qs = qs.filter(delai__in=delai)
    # Les autres filtres (module, groupe, élément, AGMO, responsable, région, district, période) : mêmes règles
    # que le tableau de bord (« Voir les activités » y renvoie avec ses filtres).
    qs = filtrer(qs, request.GET)
    couleurs = valeurs(request.GET, "couleur")
    if couleurs:
        qs = qs.filter(pk__in=[a.pk for a in filtrer_couleur(qs, couleurs)])
    return qs, (q, statut, delai, module)


@login_required
def mes_activites(request):
    from referentiels.models import GroupeCout
    from tableaux_de_bord.views import COULEURS, choix_elements, choix_periodes, choix_types, valeurs
    base = services.activites_visibles(request.user).select_related(
        "intervention__module", "entite_agmo", "responsable_pr", "entite_sr", "type"
    ).prefetch_related("taches__etape")
    qs, (q, statut, delai, module) = filtrer_activites(request, base)
    compte = Counter(base.values_list("statut", flat=True))
    lignes = [(a, services.explication(a)) for a in qs]
    return render(request, "activites/mes_activites.html", {
        "lignes": lignes,
        "definitions_statut": services.DEFINITIONS_STATUT,
        "definitions_delai": services.DEFINITIONS_DELAI,
        "total": base.count(),
        "cartes": [(c, l, compte[c]) for c, l in StatutActivite.choices],
        "en_retard": base.filter(delai=Delai.EN_RETARD).count(),
        "statuts": StatutActivite.choices,
        "delais": Delai.choices,
        "modules": [(str(m.id), str(m)) for m in Module.objects.filter(interventions__activites__in=base).distinct()],
        "groupes": [(g.code, str(g)) for g in GroupeCout.objects.filter(elements__activites__in=base).distinct().order_by("numero")],
        "elements": choix_elements(valeurs(request.GET, "groupe")),
        "types": choix_types(),
        "periodes": choix_periodes(), "couleurs": COULEURS,
        "filtres": {"q": q, "statut": statut, "delai": delai, "module": module,
                    **{k: valeurs(request.GET, k) for k in ("groupe", "element", "periode", "couleur", "type")}},
        # Filtres venus du tableau de bord sans case dans ce formulaire : gardés tels quels.
        "caches": [(k, valeurs(request.GET, k)) for k in ("agmo", "responsable", "region", "district")],
    })


def _nombre(d):
    """Affiche 3 au lieu de 3.00, et 2.5 au lieu de 2.50."""
    if d is None:
        return None
    return int(d) if d == int(d) else d.normalize()


def _activite_autorisee(request, code):
    activite = get_object_or_404(Activite, code_tom2pro=code, archivee=False)
    if not services.peut_saisir(request.user, activite):
        raise PermissionDenied("Cette activité n'est pas dans votre périmètre.")
    return activite


@login_required
def fiche_activite(request, code):
    activite = _activite_autorisee(request, code)
    filtres_retour = request.GET.copy()
    origine = filtres_retour.pop("origine", [""])[-1]
    destination, libelle_retour = {
        "taches": ("tableau_taches", "Tâches"),
        "a_valider": ("a_valider", "À valider"),
        "gestion_activites": ("gestion_activites", "Gestion des activités"),
    }.get(origine, ("mes_activites", "Mes activités"))
    url_fiche = reverse("fiche_activite", kwargs={"code": code}, query=request.GET)
    taches_qs = activite.taches.select_related("etape").order_by("etape__ordre")
    formset = TacheFormSet(queryset=taches_qs, prefix="t")
    form_ind = IndicateurForm(initial={
        "cible": _nombre(activite.cible), "resultat_realise": _nombre(activite.resultat_realise), "details": activite.details,
        "cause_ecarts": activite.cause_ecarts, "mesure_attenuation": activite.mesure_attenuation,
    })
    form_fin = FinancierForm(initial={"realisation_cumulee": activite.realisation_cumulee,
                                      "forecast_reste": activite.forecast_reste})
    confirmation_recul = None
    # RG8 : un AgMo voit dans les champs ce qu'il a proposé (en attente), pas l'ancienne valeur officielle.
    directe = services.peut_valider(request.user, activite)
    props = {} if directe else services.propositions(activite)

    def montrer_propositions(fs, fi, ff):
        if not props:
            return
        for f in fs.forms:
            for (tid, champ), v in props.items():
                if f.instance and tid == f.instance.id and champ in f.fields:
                    f.initial[champ] = v
        for form in (fi, ff):
            if not form.is_bound:
                for (tid, champ), v in props.items():
                    if tid is None and champ in form.fields:
                        form.initial[champ] = _nombre(v) if champ in ("cible", "resultat_realise") else v

    montrer_propositions(formset, form_ind, form_fin)

    if request.method == "POST" and request.POST.get("action") == "taches":
        formset = TacheFormSet(request.POST, queryset=taches_qs, prefix="t")
        montrer_propositions(formset, form_ind, form_fin)
        if formset.is_valid():
            changements = [
                (f.instance, {c: f.cleaned_data[c] for c in f.changed_data})
                for f in formset.forms if f.has_changed()
            ]
            if not changements:
                messages.info(request, "Aucune modification.")
                return redirect(url_fiche)
            nouvelles_dates = {
                t.id: v["date_realisation"] for t, v in changements if "date_realisation" in v
            }
            futur = services.simuler_statut(activite, nouvelles_dates)
            erreurs = services.erreurs_chronologie(activite, nouvelles_dates, props)
            if erreurs:
                for code_etape, msgs in erreurs.items():
                    for m in msgs:
                        messages.error(request, f"{code_etape} : {m}")
            elif services.statut_recule(activite.statut, futur) and not request.POST.get("confirmer_recul"):
                confirmation_recul = futur  # UC09 A4 : demander une confirmation
            else:
                try:
                    # Recharger les tâches d'origine : le formset a déjà modifié les instances en mémoire.
                    originales = {t.id: t for t in activite.taches.select_related("etape")}
                    res = services.enregistrer_taches(
                        request.user, activite, [(originales[t.id], v) for t, v in changements]
                    )
                    if res["en_attente"]:
                        messages.success(request, "Tâches soumises à la validation du Responsable UCP. Elles comptent dans "
                                         f"les tableaux de bord dès leur validation (statut proposé : {res['statut_propose']}).")
                    else:
                        messages.success(request, f"Tâches enregistrées. Statut : {res['nouveau_statut']}.")
                    return redirect(url_fiche)
                except ValidationError as e:
                    for etape, msgs in e.message_dict.items():
                        for m in msgs:
                            messages.error(request, f"{etape} : {m}")

    elif request.method == "POST" and request.POST.get("action") == "indicateur":
        form_ind = IndicateurForm(request.POST)
        if form_ind.is_valid():
            d = form_ind.cleaned_data
            try:
                res = services.enregistrer_indicateur(request.user, activite, d, d.get("motif_cible", ""))
                msg = "Indicateur enregistré."
                if res["cible_en_attente"]:
                    msg += " La nouvelle cible attend la validation du Responsable UCP."
                elif not services.peut_valider(request.user, activite):
                    msg += " Votre saisie est soumise à la validation du Responsable UCP : elle compte dès sa validation."
                messages.success(request, msg)
                return redirect(url_fiche)
            except ValidationError as e:
                for champ, msgs in e.message_dict.items():
                    for m in msgs:
                        form_ind.add_error(champ if champ in form_ind.fields else None, m)

    elif request.method == "POST" and request.POST.get("action") == "financier":
        form_fin = FinancierForm(request.POST)
        if form_fin.is_valid():
            try:
                changes = services.enregistrer_financier(request.user, activite, form_fin.cleaned_data)
                if not changes:
                    messages.info(request, "Aucune modification.")
                elif services.peut_valider(request.user, activite):
                    messages.success(request, "Suivi financier enregistré.")
                else:
                    messages.success(request, "Forecast enregistré. Il est soumis à la validation du Responsable UCP.")
                return redirect(url_fiche)
            except ValidationError as e:
                for champ, msgs in e.message_dict.items():
                    for m in msgs:
                        form_fin.add_error(champ if champ in form_fin.fields else None, m)

    activite.refresh_from_db()
    from budget import services as budget_services
    ligne_gc7 = getattr(activite, "ligne_budgetaire", None)
    gc7 = None
    if ligne_gc7:
        gc7 = {"ligne": ligne_gc7, "cumul": budget_services.cumul(ligne_gc7), "ecart": budget_services.ecart(ligne_gc7),
               "a_expliquer": budget_services.a_expliquer(ligne_gc7),
               "periodes": [(p, r) for p, r in zip(budget_services.periodes_du(activite.programme),
                                                   budget_services.montants(ligne_gc7, budget_services.periodes_du(activite.programme)))]}
    from journal.historique import pour_activite
    from .gantt import gantt
    return render(request, "activites/fiche.html", {
        "destination_retour": destination,
        "url_retour": reverse(destination, query=filtres_retour),
        "libelle_retour": libelle_retour,
        "gantt": gantt(activite),
        "historique": pour_activite(activite),
        "gc7": gc7,
        "form_fin": form_fin,
        "est_admin": services.est_admin(request.user),
        "a": activite,
        "ex": services.explication(activite),
        "formset": formset,
        "lignes": list(zip(formset.forms, taches_qs)),
        "form_ind": form_ind,
        "justification_requise": services.justification_obligatoire(activite),
        "cible_en_attente": services.cible_en_attente(activite),
        "saisies_en_attente": activite.saisies.filter(etat="Soumise").count(),
        "propositions_visibles": bool(props),
        "saisies_renvoyees": [(x, _decrire(x)) for x in activite.saisies.filter(etat="Renvoyée")
                              .exclude(commentaire_valideur__startswith="Remplacée")
                              .select_related("tache__etape", "valideur").order_by("-date_decision")],
        "peut_valider": services.peut_valider(request.user, activite),
        "confirmation_recul": confirmation_recul,
        "aujourd_hui": date.today(),
    })


# --- UC12 : À valider -------------------------------------------------------------------

def _decrire(s):
    """Libellé lisible d'une saisie pour l'écran À valider."""
    quoi = services.LIBELLES_CHAMPS.get(s.champ, s.champ)
    if s.tache_id:
        quoi = f"{s.tache.etape.code} {s.tache.etape.libelle} — {quoi}"
    return quoi


@login_required
def a_valider(request):
    user = request.user
    if not (services.est_admin(user) or user.est_responsable_ucp):
        raise PermissionDenied("Écran réservé aux Responsables UCP.")
    qs = services.saisies_a_valider(user)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "valider_lot":
            ids = request.POST.getlist("saisie")
            if not ids:
                messages.info(request, "Cochez au moins une saisie.")
            else:
                ok, erreurs = services.valider_lot(user, qs.filter(pk__in=ids))
                if ok:
                    messages.success(request, f"{ok} saisie{'s' if ok > 1 else ''} validée{'s' if ok > 1 else ''}.")
                for e in erreurs:
                    messages.error(request, e)
        elif action in ("valider", "renvoyer"):
            saisie = get_object_or_404(qs, pk=request.POST.get("id"))
            try:
                if action == "valider":
                    services.valider(user, saisie)
                    messages.success(request, f"Saisie validée ({saisie.activite.code_tom2pro}).")
                else:
                    services.renvoyer(user, saisie, request.POST.get("commentaire", ""))
                    messages.warning(request, f"Saisie renvoyée à {saisie.auteur} ({saisie.activite.code_tom2pro}).")
            except (ValidationError, PermissionDenied) as e:
                messages.error(request, " ".join(getattr(e, "messages", [str(e)])))
        return redirect("a_valider")

    groupes = {}
    for s in qs:
        groupes.setdefault(s.activite, []).append((s, _decrire(s)))
    return render(request, "activites/a_valider.html", {"groupes": groupes.items(), "total": qs.count()})
