"""Écrans des recommandations (UC13 à UC15) : remplace les feuilles Tableau de suivi et Tableau de bord."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from activites.services import est_admin
from referentiels.choix import StatutRecommandation, Urgence
from referentiels.models import Responsable

from . import services
from .forms import RecommandationForm, SuiviForm
from .models import Axe, Recommandation


@login_required
def liste(request):
    aujourd_hui = date.today()
    base = services.visibles(request.user).select_related("axe__evaluation", "lead") \
        .prefetch_related("suivis", "entites_liees", "sous_actions").order_by("axe__evaluation__titre", "numero")
    from tableaux_de_bord.views import valeurs
    f = {k: request.GET.get(k, "") for k in ("q", "cloture")}
    f.update({k: valeurs(request.GET, k) for k in ("axe", "lead", "statut", "urgence")})  # choix multiples (ch. 6)
    qs = base
    if f["q"]:
        qs = qs.filter(Q(sous_theme__icontains=f["q"]) | Q(constat__icontains=f["q"]) |
                       Q(recommandations__icontains=f["q"]) | Q(texte_responsables__icontains=f["q"]))
    if f["axe"]:
        qs = qs.filter(axe__libelle__in=f["axe"])
    if f["lead"]:
        qs = qs.filter(lead__code__in=f["lead"])
    if f["statut"]:
        qs = qs.filter(statut__in=f["statut"])
    lignes = []
    for r in qs:
        urg = services.urgence_affichee(r, aujourd_hui)
        prop = services.cloture_proposee(r)
        if f["urgence"] and urg not in f["urgence"]:
            continue
        if f["cloture"] and not prop:
            continue
        # Les commentaires repris d'Excel n'ont pas de date connue : on ne les compte pas.
        dernier = max((s.date for s in r.suivis.all() if s.auteur_id), default=None)
        lignes.append({"r": r, "urgence": urg, "jours": r.jours_restants(aujourd_hui), "proposition": prop,
                       "dernier_suivi": dernier, "avancement": r.avancement()})
    tout = list(base)
    # Chiffres, graphiques et frise suivent les filtres (ch. 10 : tout se met à jour quand on filtre).
    filtrees = [l["r"] for l in lignes]
    synth = services.synthese(filtrees, aujourd_hui)
    repartitions = {
        "statut": {"libelles": [l for _, l, _ in synth["par_statut"]], "valeurs": [n for _, _, n in synth["par_statut"]]},
        "urgence": {"libelles": [u for u, _ in synth["par_urgence"]], "valeurs": [n for _, n in synth["par_urgence"]]},
        "axe": {"libelles": [a for a, _ in synth["par_axe"]], "valeurs": [n for _, n in synth["par_axe"]]},
        "lead": {"libelles": [l for l, _ in synth["par_lead"]], "valeurs": [n for _, n in synth["par_lead"]]},
    }
    from django.urls import reverse

    from .frise import frise
    return render(request, "recommandations/liste.html", {
        "repartitions": repartitions, "filtre_actif": any(f.values()), "total_general": len(tout),
        "frise": frise(filtrees, lambda pk: reverse("recommandation", args=[pk]), aujourd_hui),
        "graphiques": [("statut", "statut"), ("urgence", "urgence"), ("axe", "axe"), ("lead", "Lead UCP")],
        "lignes": lignes, "s": synth, "f": f,
        "axes": [(a, a) for a in sorted({r.axe.libelle for r in tout})],
        "leads": [(c, c) for c in sorted({r.lead.code for r in tout})],
        "statuts": services.STATUTS_SAISISSABLES,
        "urgences": [(u, u) for u in [*Urgence.values, services.SANS_URGENCE]],
        "est_admin": est_admin(request.user),
        "mes_clotures": services.a_cloturer(request.user),
    })


def _reco_visible(request, pk):
    reco = get_object_or_404(Recommandation.objects.select_related("axe__evaluation", "lead"), pk=pk)
    if not services.peut_voir(request.user, reco):
        raise PermissionDenied("Cette recommandation n'est pas dans votre périmètre.")
    return reco


@login_required
def detail(request, pk):
    reco = _reco_visible(request, pk)
    form = SuiviForm(request.POST or None, reco=reco, user=request.user)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            suivi = services.ajouter_suivi(request.user, reco, d["commentaire"], d.get("statut", ""),
                                           d.get("proposer_cloture", False))
            if suivi.proposition_cloture:
                messages.success(request, f"Suivi enregistré. La proposition de clôture est envoyée au Lead {reco.lead}.")
            elif suivi.statut:
                messages.success(request, f"Suivi enregistré. Statut : {suivi.statut}.")
            else:
                messages.success(request, "Suivi enregistré.")
            return redirect("recommandation", pk=reco.pk)
        except ValidationError as e:
            for champ, msgs in e.message_dict.items():
                for m in msgs:
                    form.add_error(champ if champ in form.fields else None, m)
    return render(request, "recommandations/detail.html", {
        "r": reco, "form": form, "urgence": services.urgence_affichee(reco), "jours": reco.jours_restants(),
        "suivis": reco.suivis.select_related("auteur"), "proposition": services.cloture_proposee(reco),
        "est_lead": services.est_lead(request.user, reco), "est_admin": est_admin(request.user),
        "sous_actions": [(sa, services.peut_avancer(request.user, sa), sa.en_retard())
                         for sa in reco.sous_actions.select_related("responsable", "entite")],
        "avancement": reco.avancement(), "gere_sous_actions": services.peut_gerer_sous_actions(request.user, reco),
        "statuts_sa": services.STATUTS_SAISISSABLES,
        "pieces": [(pj, services.peut_supprimer_piece(request.user, pj))
                   for pj in reco.pieces.select_related("deposee_par", "sous_action")],
        "peut_deposer": reco.statut != StatutRecommandation.REALISE or services.peut_changer_statut(request.user, reco),
        "extensions": ", ".join(sorted(e[1:] for e in services.EXTENSIONS_PIECES)),
    })


def _admin(request):
    if not est_admin(request.user):
        raise PermissionDenied("Réservé à l'administrateur.")


@login_required
def editer(request, pk=None):
    _admin(request)
    reco = get_object_or_404(Recommandation, pk=pk) if pk else None
    form = RecommandationForm(request.POST or None, instance=reco)
    if request.method == "POST" and form.is_valid():
        r = form.save()
        messages.success(request, f"Recommandation n°{r.numero} enregistrée.")
        return redirect("recommandation", pk=r.pk)
    return render(request, "recommandations/form.html", {"form": form, "r": reco})


@login_required
@require_POST
def archiver(request, pk):
    _admin(request)
    reco = get_object_or_404(Recommandation, pk=pk)
    reco.archivee = request.POST.get("restaurer") != "1"
    reco.save(update_fields=["archivee"])
    messages.success(request, f"Recommandation n°{reco.numero} {'archivée' if reco.archivee else 'restaurée'}.")
    return redirect("recommandations")


# --- V2 : sous-actions -------------------------------------------------------------------------

@login_required
def sous_action(request, pk, sa_pk=None):
    """Ajout ou modification d'une sous-action (Lead ou administrateur)."""
    from .forms import SousActionForm
    from .models import SousAction
    reco = _reco_visible(request, pk)
    if not services.peut_gerer_sous_actions(request.user, reco):
        raise PermissionDenied("Seul le Lead UCP de la recommandation gère ses sous-actions.")
    sa = get_object_or_404(SousAction, pk=sa_pk, recommandation=reco) if sa_pk else None
    form = SousActionForm(request.POST or None, instance=sa)
    if request.method == "POST":
        if request.POST.get("supprimer") and sa:
            services.supprimer_sous_action(request.user, sa)
            messages.success(request, "Sous-action supprimée.")
            return redirect("recommandation", pk=reco.pk)
        if form.is_valid():
            services.enregistrer_sous_action(request.user, reco, form.save(commit=False))
            messages.success(request, "Sous-action enregistrée.")
            return redirect("recommandation", pk=reco.pk)
    return render(request, "recommandations/sous_action.html", {"r": reco, "form": form, "sa": sa})


@login_required
@require_POST
def avancer_sous_action(request, pk, sa_pk):
    from .models import SousAction
    reco = _reco_visible(request, pk)
    sa = get_object_or_404(SousAction, pk=sa_pk, recommandation=reco)
    try:
        services.avancer_sous_action(request.user, sa, request.POST.get("statut", ""), request.POST.get("commentaire", ""))
        messages.success(request, f"Avancement enregistré : {sa.statut}.")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("recommandation", pk=reco.pk)


# --- V2 (RG34) : pièces justificatives --------------------------------------------------------

@login_required
@require_POST
def deposer_piece(request, pk):
    from .models import SousAction
    reco = _reco_visible(request, pk)
    fichier = request.FILES.get("fichier")
    if not fichier:
        messages.error(request, "Choisissez un fichier.")
        return redirect("recommandation", pk=reco.pk)
    sa = None
    if request.POST.get("sous_action"):
        sa = SousAction.objects.filter(pk=request.POST["sous_action"], recommandation=reco).first()
    try:
        p = services.deposer_piece(request.user, reco, fichier, request.POST.get("description", ""), sa)
        messages.success(request, f"Pièce jointe ajoutée : {p.nom_original}.")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    return redirect("recommandation", pk=reco.pk)


@login_required
def telecharger_piece(request, pk, piece_pk):
    """Téléchargement contrôlé : les fichiers ne sont jamais servis directement depuis media/."""
    from django.http import FileResponse, Http404

    from .models import PieceJointe
    reco = _reco_visible(request, pk)
    piece = get_object_or_404(PieceJointe, pk=piece_pk, recommandation=reco)
    try:
        return FileResponse(piece.fichier.open("rb"), as_attachment=True, filename=piece.nom_original)
    except FileNotFoundError:
        raise Http404("Fichier introuvable sur le serveur.")


@login_required
@require_POST
def supprimer_piece(request, pk, piece_pk):
    from .models import PieceJointe
    reco = _reco_visible(request, pk)
    piece = get_object_or_404(PieceJointe, pk=piece_pk, recommandation=reco)
    services.supprimer_piece(request.user, piece)
    messages.success(request, f"Pièce jointe supprimée : {piece.nom_original}.")
    return redirect("recommandation", pk=reco.pk)
