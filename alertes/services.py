"""UC19 — Alertes du lundi.

1. Un e-mail par échéance (cahier des charges, ch. 7) : chaque tâche non réalisée dont la date prévue tombe dans
   les 30 jours ou est dépassée, et chaque recommandation non réalisée en retard ou urgente.
   Objet : « [e-M&E Alerte] Tâche T5 échéance dans 10j - N001 ». Corps : activité, tâche, date prévue, jours
   restants, lien direct.
   Destinataires d'une tâche : AgMo de l'activité, Responsable PR, Responsable SR (comptes de l'entité SR).
   Destinataires d'une recommandation : Lead, responsables liés, AgMo des entités liées.
   L'alerte s'arrête dès que la date de réalisation est saisie (tâche) ou que le statut est « Réalisé » (reco).
2. Un récapitulatif par personne pour le reste, seulement s'il y a quelque chose à faire :
   - AgMo : saisies renvoyées à corriger ; sous-actions en retard.
   - Responsable UCP : saisies en attente de sa validation depuis plus de N jours (RG9, paramètre) ;
     clôtures de recommandations proposées à décider ; sous-actions en retard.
   - Administrateur : vue d'ensemble, demandes de compte en attente, comptes verrouillés, écarts GC7 à expliquer.
Chaque e-mail part au plus une fois par semaine à chaque personne (sauf envoi forcé).
"""
import logging
from datetime import date, timedelta

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from activites import services as act
from activites.models import Activite, Saisie, Tache
from comptes.models import DemandeCompte, Utilisateur
from recommandations import services as reco
from recommandations.models import Recommandation
from referentiels.choix import EtatSaisie, StatutActivite, StatutRecommandation
from referentiels.models import Parametre

journal = logging.getLogger("eme.alertes")

from .models import AlerteEcheance, AlerteEnvoyee

CLOTUREES = [StatutActivite.TERMINEE, StatutActivite.ABANDONNEE]


def _url(nom, *args):
    return getattr(settings, "EME_URL_BASE", "").rstrip("/") + reverse(nom, args=args)


def taches_en_retard(activites, aujourd_hui):
    return (Tache.objects.filter(activite__in=activites, date_prevue__lt=aujourd_hui, date_realisation__isnull=True)
            .exclude(activite__statut__in=CLOTUREES).select_related("activite", "etape")
            .order_by("activite__code_tom2pro", "etape__ordre"))


JOURS_AVANT_ECHEANCE = 30  # cahier des charges : alerte à partir de 30 jours avant l'échéance


def taches_a_echeance(activites, aujourd_hui, jours=JOURS_AVANT_ECHEANCE):
    """Tâches non réalisées dont la date prévue tombe dans les `jours` prochains jours (aujourd'hui compris)."""
    return (Tache.objects.filter(activite__in=activites, date_prevue__gte=aujourd_hui,
                                 date_prevue__lte=aujourd_hui + timedelta(days=jours), date_realisation__isnull=True)
            .exclude(activite__statut__in=CLOTUREES).select_related("activite", "etape")
            .order_by("date_prevue", "activite__code_tom2pro"))


# --- Un e-mail par échéance (ch. 7) -----------------------------------------------------------------

def _quand(jours):
    if jours > 0:
        return f"échéance dans {jours}j"
    return "échéance aujourd'hui" if jours == 0 else f"en retard de {-jours}j"


def _jours_texte(jours):
    if jours > 0:
        return f"{jours} jour{'s' if jours > 1 else ''}"
    return "0 (échéance aujourd'hui)" if jours == 0 else f"échéance dépassée de {-jours} jour{'s' if jours < -1 else ''}"


def _comptes():
    return Utilisateur.objects.filter(is_active=True).exclude(email="")


def destinataires_tache(activite):
    """[(utilisateur, rôles)] : AgMo de l'activité (RG18 : jusqu'à 2 comptes), Responsable PR, Responsable SR."""
    roles = {}
    for u in _comptes().filter(est_agmo=True, entite_id=activite.entite_agmo_id):
        roles.setdefault(u, []).append("AgMo")
    for u in _comptes().filter(responsable_id=activite.responsable_pr_id):
        roles.setdefault(u, []).append("Responsable PR")
    if activite.entite_sr_id:
        for u in _comptes().filter(entite_id=activite.entite_sr_id):
            roles.setdefault(u, []).append("Responsable SR")
    return sorted(roles.items(), key=lambda x: x[0].username)


def destinataires_reco(r):
    """[(utilisateur, rôles)] : Lead, responsables liés, AgMo des entités liées."""
    roles = {}
    for u in _comptes().filter(responsable_id=r.lead_id):
        roles.setdefault(u, []).append("Lead")
    for u in _comptes().filter(responsable__in=r.responsables_lies.all()).exclude(responsable_id=r.lead_id):
        roles.setdefault(u, []).append("Responsable lié")
    for u in _comptes().filter(est_agmo=True, entite__in=r.entites_liees.all()):
        roles.setdefault(u, []).append("AgMo de l'entité")
    return sorted(roles.items(), key=lambda x: x[0].username)


def echeances(aujourd_hui=None):
    """Toutes les échéances à signaler aujourd'hui : [{cle, objet, corps(roles), lien, destinataires}]."""
    aujourd_hui = aujourd_hui or date.today()
    out = []
    taches = (Tache.objects.filter(activite__archivee=False, date_realisation__isnull=True, date_prevue__isnull=False,
                                   date_prevue__lte=aujourd_hui + timedelta(days=JOURS_AVANT_ECHEANCE))
              .exclude(activite__statut__in=CLOTUREES).select_related("activite", "etape")
              .order_by("date_prevue", "activite__code_tom2pro", "etape__ordre"))
    for t in taches:
        a, j = t.activite, (t.date_prevue - aujourd_hui).days
        lien = _url("fiche_activite", a.code_tom2pro)
        out.append({
            "cle": f"tache:{t.pk}", "type": "tache", "jours": j, "lien": lien,
            "objet": f"[e-M&E Alerte] Tâche T{t.etape.ordre} {_quand(j)} - {a.code_tom2pro}",
            "lignes": [f"Activité : {a.code_tom2pro} — {a.intitule}",
                       f"Tâche : T{t.etape.ordre} — {t.etape.libelle}",
                       f"Date prévue : {t.date_prevue:%d/%m/%Y}",
                       f"Jours restants : {_jours_texte(j)}",
                       f"Lien direct : {lien}"],
            "fin": "L'alerte s'arrête dès que la date de réalisation de la tâche est saisie dans e-M&E.",
            "destinataires": destinataires_tache(a),
        })
    recos = (Recommandation.objects.filter(archivee=False, date_indicative__isnull=False,
                                           date_indicative__lte=aujourd_hui + timedelta(days=JOURS_AVANT_ECHEANCE))
             .exclude(statut=StatutRecommandation.REALISE).select_related("lead", "axe")
             .prefetch_related("responsables_lies", "entites_liees").order_by("date_indicative", "numero"))
    for r in recos:
        j = r.jours_restants(aujourd_hui)
        lien = _url("recommandation", r.pk)
        out.append({
            "cle": f"reco:{r.pk}", "type": "reco", "jours": j, "lien": lien,
            "objet": f"[e-M&E Alerte] Recommandation N°{r.numero} {_quand(j)}",
            "lignes": [f"Recommandation : N°{r.numero} — {r.sous_theme or r.axe}",
                       f"Axe : {r.axe}", f"Lead : {r.lead}", f"Statut : {r.statut}",
                       f"Date indicative : {r.date_indicative:%d/%m/%Y}",
                       f"Jours restants : {_jours_texte(j)}",
                       f"Lien direct : {lien}"],
            "fin": "L'alerte s'arrête dès que le Lead déclare la recommandation « Réalisé ».",
            "destinataires": destinataires_reco(r),
        })
    return out


def corps_echeance(user, e, roles):
    return "\n".join([f"Bonjour {user.first_name or user.username},", ""] + e["lignes"] + [
        "", f"Vous recevez cet e-mail en tant que : {', '.join(roles)}.", e["fin"], "", "e-M&E — UCP", "",
        "(Message automatique envoyé chaque lundi, à partir de 30 jours avant l'échéance.)"])


def echeances_par_personne(aujourd_hui=None):
    """{utilisateur: [échéance, …]} pour l'aperçu de l'administrateur."""
    par = {}
    for e in echeances(aujourd_hui):
        for u, _ in e["destinataires"]:
            par.setdefault(u, []).append(e)
    return par


def contenu_pour(user, aujourd_hui=None):
    """Liste de sections [(titre, [(texte, lien), …])] ; vide s'il n'y a rien à signaler."""
    aujourd_hui = aujourd_hui or date.today()
    sections = []

    # Saisies renvoyées à corriger (auteur).
    renvoyees = (Saisie.objects.filter(auteur=user, etat=EtatSaisie.RENVOYEE)
                 .exclude(commentaire_valideur__startswith="Remplacée").select_related("activite"))
    renvoyees = [s for s in renvoyees if s.date_decision and s.date_decision.date() >= aujourd_hui - timedelta(days=30)]
    if renvoyees:
        sections.append((f"Saisies renvoyées à corriger ({len(renvoyees)})", [
            (f"{s.activite.code_tom2pro} · {act.LIBELLES_CHAMPS.get(s.champ, s.champ)} — {s.commentaire_valideur}",
             _url("fiche_activite", s.activite.code_tom2pro)) for s in renvoyees]))

    # Saisies à valider depuis plus de N jours (RG9).
    if user.est_responsable_ucp or act.est_admin(user):
        anciennes = []
        for s in act.saisies_a_valider(user):
            delai = int(Parametre.lire(s.activite.programme, Parametre.DELAI_ATTENTE_ALERTE))
            if s.date_soumission.date() <= aujourd_hui - timedelta(days=delai):
                anciennes.append(s)
        if anciennes and user.est_responsable_ucp:
            sections.append((f"Saisies qui attendent votre validation ({len(anciennes)})", [
                (f"{s.activite.code_tom2pro} · {act.LIBELLES_CHAMPS.get(s.champ, s.champ)} — soumise le "
                 f"{timezone.localtime(s.date_soumission):%d/%m/%Y} par {s.auteur}", _url("a_valider"))
                for s in anciennes[:30]]))

    # Recommandations : clôtures proposées (les retards et urgences partent en e-mails d'échéance).
    if user.responsable_id:
        prop = reco.a_cloturer(user)
        if prop:
            sections.append((f"Clôtures proposées à décider ({len(prop)})",
                             [(f"N°{r.numero} {r.sous_theme}", _url("recommandation", r.pk)) for r in prop]))

    # V2 : sous-actions en retard dont l'utilisateur est porteur (ou Lead de la recommandation).
    from recommandations.models import SousAction
    filtre = Q(pk__in=[])
    if user.responsable_id:
        filtre |= Q(responsable_id=user.responsable_id) | Q(recommandation__lead_id=user.responsable_id)
    if user.est_agmo and user.entite_id:
        filtre |= Q(entite_id=user.entite_id)
    sa_retard = [sa for sa in SousAction.objects.filter(filtre, recommandation__archivee=False, date_prevue__lt=aujourd_hui)
                 .exclude(statut=StatutRecommandation.REALISE).select_related("recommandation").distinct()
                 .order_by("date_prevue")]
    if sa_retard:
        sections.append((f"Sous-actions de recommandations en retard ({len(sa_retard)})", [
            (f"{sa.recommandation.numero}.{sa.ordre} {sa.libelle} — échéance {sa.date_prevue:%d/%m/%Y}",
             _url("recommandation", sa.recommandation_id)) for sa in sa_retard[:30]]))

    # Administrateur : vue d'ensemble.
    if act.est_admin(user):
        n_ret = taches_en_retard(Activite.objects.filter(archivee=False), aujourd_hui)
        n_act = n_ret.values("activite").distinct().count()
        resume = []
        if n_act:
            resume.append((f"{n_ret.count()} tâche(s) en retard dans {n_act} activité(s)", _url("mes_activites") + "?delai=En+retard"))
        n_venir = taches_a_echeance(Activite.objects.filter(archivee=False), aujourd_hui).count()
        if n_venir:
            resume.append((f"{n_venir} tâche(s) à réaliser dans les {JOURS_AVANT_ECHEANCE} jours", _url("mes_activites")))
        vieilles = [s for s in act.saisies_a_valider(user) if s.date_soumission.date() <= aujourd_hui - timedelta(
            days=int(Parametre.lire(s.activite.programme, Parametre.DELAI_ATTENTE_ALERTE)))]
        if vieilles:
            resume.append((f"{len(vieilles)} saisie(s) en attente de validation depuis trop longtemps", _url("a_valider")))
        if resume:
            sections.append(("Vue d'ensemble", resume))
        n = DemandeCompte.objects.filter(etat="En attente").count()
        if n:
            sections.append(("Administration", [(f"{n} demande(s) de compte en attente", _url("comptes"))]))
        verrous = [u for u in Utilisateur.objects.filter(verrouille_jusqua__isnull=False) if u.est_verrouille()]
        if verrous:
            sections.append(("Comptes verrouillés", [(u.username, _url("comptes_compte", u.pk)) for u in verrous]))
        from budget.models import LigneBudgetaire
        from budget.services import a_expliquer
        n_gc7 = sum(1 for l in LigneBudgetaire.objects.filter(activite__isnull=False)
                    .select_related("activite").prefetch_related("realisations") if a_expliquer(l))
        if n_gc7:
            sections.append(("Budget GC7", [(f"{n_gc7} écart(s) e-M&E ↔ GC7 à expliquer", _url("budget") + "?vue=a_expliquer")]))
    return sections


def texte_email(user, sections):
    lignes = [f"Bonjour {user.first_name or user.username},", "", "Voici ce qui vous attend cette semaine dans e-M&E :", ""]
    for titre, items in sections:
        lignes.append(titre.upper())
        for texte, lien in items:
            lignes.append(f"  • {texte}")
            lignes.append(f"    {lien}")
        lignes.append("")
    lignes += ["Bonne semaine,", "e-M&E — UCP", "",
               "(Message automatique envoyé chaque lundi. Vous ne le recevez que s'il y a quelque chose à faire.)"]
    return "\n".join(lignes)


def destinataires():
    return Utilisateur.objects.filter(is_active=True).exclude(email="").filter(
        Q(est_agmo=True) | Q(est_responsable_ucp=True) | Q(est_admin_eme=True) | Q(is_superuser=True)).order_by("username")


def recalculer_delais(aujourd_hui=None):
    """Le délai « En retard » dépend du jour : on le remet à jour pour toutes les activités."""
    n = 0
    for a in Activite.objects.filter(archivee=False).prefetch_related("taches__etape"):
        avant = a.delai
        act.recalculer(a, aujourd_hui)
        n += a.delai != avant
    return n


def envoyer_alertes(aujourd_hui=None, forcer=False):
    aujourd_hui = aujourd_hui or timezone.localdate()
    lundi = aujourd_hui - timedelta(days=aujourd_hui.weekday())
    rapport = {"date": str(aujourd_hui), "envoyees": 0, "deja": 0, "sans_objet": 0, "detail": [],
               "echeances": 0, "echeances_envoyees": 0, "echeances_deja": 0, "echeances_sans_destinataire": 0,
               "delais_mis_a_jour": recalculer_delais(aujourd_hui)}
    rapport["echecs"] = 0
    connexion = get_connection(fail_silently=False)

    def envoyer(message):
        """Envoie un e-mail. Faux si le serveur d'envoi refuse ou ne répond pas : l'alerte n'est alors pas notée
        comme envoyée, elle repartira au prochain passage (rattrapage du lundi, chaque jour de la semaine)."""
        try:
            return connexion.send_messages([message]) == 1
        except Exception as e:  # pas d'Internet, mot de passe d'application refusé, quota Gmail…
            rapport["echecs"] += 1
            journal.warning("Alerte non envoyée à %s (%s : %s)", message.to[0], e.__class__.__name__, e)
            return False

    # 1. Un e-mail par échéance et par destinataire.
    deja = set() if forcer else set(AlerteEcheance.objects.filter(date__gte=lundi).values_list("destinataire_id", "cle"))
    for e in echeances(aujourd_hui):
        rapport["echeances"] += 1
        if not e["destinataires"]:
            rapport["echeances_sans_destinataire"] += 1
            continue
        envoyes = []
        for u, roles in e["destinataires"]:
            if (u.pk, e["cle"]) in deja:
                rapport["echeances_deja"] += 1
                continue
            if envoyer(EmailMessage(e["objet"], corps_echeance(u, e, roles), settings.DEFAULT_FROM_EMAIL, [u.email])):
                AlerteEcheance.objects.update_or_create(destinataire=u, cle=e["cle"], date=aujourd_hui,
                                                        defaults={"objet": e["objet"][:200]})
                envoyes.append(u.email)
        if envoyes:
            rapport["echeances_envoyees"] += len(envoyes)
            rapport["detail"].append(f"{e['objet']} → " + ", ".join(envoyes))

    # 2. Récapitulatif par personne (le reste).
    for u in destinataires():
        if not forcer and AlerteEnvoyee.objects.filter(destinataire=u, date__gte=lundi).exists():
            rapport["deja"] += 1
            continue
        sections = contenu_pour(u, aujourd_hui)
        if not sections:
            rapport["sans_objet"] += 1
            continue
        if not envoyer(EmailMessage("e-M&E : vos points de la semaine", texte_email(u, sections),
                                    settings.DEFAULT_FROM_EMAIL, [u.email])):
            continue
        AlerteEnvoyee.objects.update_or_create(destinataire=u, date=aujourd_hui, defaults={
            "contenu": {"sections": [[t, [x for x, _ in items]] for t, items in sections]}})
        rapport["envoyees"] += 1
        rapport["detail"].append(f"{u.username} ({u.email}) : " + ", ".join(t for t, _ in sections))
    return rapport
