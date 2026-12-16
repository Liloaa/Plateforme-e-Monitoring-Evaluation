"""Cahier des charges, ch. 10 : frise chronologique des recommandations, dessinée en SVG côté serveur.

Une ligne par axe ; chaque recommandation est un rond numéroté placé à sa date indicative (ou à sa date de clôture
si elle est réalisée et que la clôture est datée), coloré selon son urgence. Les ronds trop proches s'empilent dans
la ligne. Les recommandations sans date (« Continu / Sans échéance ») sont listées sous la frise.
"""
from collections import OrderedDict
from datetime import date, timedelta

from referentiels.choix import StatutRecommandation, Urgence

from .services import SANS_URGENCE, urgence_affichee

LARGEUR, MARGE_G, MARGE_D, HAUT, R = 960, 240, 24, 40, 10
PAS_V = 2 * R + 4
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
# (fond, texte) : couleurs des badges d'urgence de la liste.
COULEURS = {
    Urgence.EN_RETARD: ("#dc3545", "#ffffff"), Urgence.URGENT: ("#ffc107", "#191919"),
    Urgence.A_VENIR: ("#0dcaf0", "#191919"), SANS_URGENCE: ("#198754", "#ffffff"),
}
LEGENDE = [(Urgence.EN_RETARD, "En retard"), (Urgence.URGENT, "Urgent (≤ 30 j)"), (Urgence.A_VENIR, "À venir"),
           (SANS_URGENCE, "Réalisée")]


def _fr(d):
    return d.strftime("%d/%m/%Y") if d else "—"


def frise(recos, url, aujourd_hui=None):
    """recos : recommandations à dessiner ; url(pk) : lien vers la fiche. None s'il n'y a aucune date."""
    aujourd_hui = aujourd_hui or date.today()
    points, sans_date = [], []
    for r in recos:
        realisee = r.statut == StatutRecommandation.REALISE
        d = (r.date_cloture if realisee and r.date_cloture else None) or r.date_indicative
        if not d:
            sans_date.append({"numero": r.numero, "lien": url(r.pk), "texte": r.sous_theme or str(r.axe)})
            continue
        points.append((r, d, urgence_affichee(r, aujourd_hui)))
    if not points:
        return None

    dates = [d for _, d, _ in points] + [aujourd_hui]
    debut = min(dates).replace(day=1)
    fin = (max(dates).replace(day=1) + timedelta(days=32)).replace(day=1)
    jours = max((fin - debut).days, 1)
    utile = LARGEUR - MARGE_G - MARGE_D
    x = lambda d: round(MARGE_G + (d - debut).days / jours * utile, 1)

    pas = 1 if jours <= 400 else 2 if jours <= 800 else 3
    graduations, m = [], debut
    while m < fin:
        if (m.month - 1) % pas == 0:
            milieu = min(m + timedelta(days=15 * pas), fin)
            graduations.append({"x": x(m), "x_texte": x(milieu),
                                "texte": MOIS[m.month - 1] + (f" {m.year}" if m.month == 1 or not graduations else "")})
        m = (m + timedelta(days=32)).replace(day=1)

    par_axe = OrderedDict()
    for r, d, u in sorted(points, key=lambda p: (p[0].axe.libelle, p[1], p[0].numero)):
        par_axe.setdefault(r.axe.libelle, []).append((r, d, u))

    lignes, y = [], HAUT
    for i, (axe, pts) in enumerate(par_axe.items()):
        # Empilement : chaque rond va au premier niveau où il ne touche pas le rond précédent de ce niveau.
        derniers, ronds = [], []
        for r, d, u in pts:
            px = x(d)
            niveau = next((k for k, dx in enumerate(derniers) if px - dx >= 2 * R + 2), len(derniers))
            if niveau == len(derniers):
                derniers.append(px)
            else:
                derniers[niveau] = px
            fond, texte = COULEURS.get(u, ("#6c757d", "#ffffff"))
            j = r.jours_restants(aujourd_hui)
            quand = ("réalisée" if u == SANS_URGENCE else f"échéance dépassée de {-j} j" if j is not None and j < 0
                     else f"dans {j} j" if j is not None else "")
            ronds.append({"x": px, "niveau": niveau, "numero": r.numero, "fond": fond, "texte": texte,
                          "lien": url(r.pk), "taille": 8 if r.numero >= 100 else 10,
                          "bulle": f"N°{r.numero} {r.sous_theme} — {_fr(d)} ({quand}) — Lead {r.lead} — {r.statut}"})
        hauteur = max(len(derniers), 1) * PAS_V + 8
        for rd in ronds:
            rd["y"] = y + 4 + R + 2 + rd["niveau"] * PAS_V
            rd["y_texte"] = rd["y"] + 3.5
        lignes.append({"axe": axe, "court": axe if len(axe) <= 36 else axe[:35] + "…", "y": y, "hauteur": hauteur,
                       "y_texte": y + hauteur / 2 + 4, "paire": i % 2 == 0, "ronds": ronds, "nb": len(ronds)})
        y += hauteur

    return {
        "largeur": LARGEUR, "hauteur": y + 6, "marge_g": MARGE_G, "rayon": R,
        "graduations": graduations, "lignes": lignes, "sans_date": sans_date,
        "aujourdhui": {"x": x(aujourd_hui), "texte": _fr(aujourd_hui)},
        "legende": [{"libelle": l, "fond": COULEURS[u][0]} for u, l in LEGENDE],
    }
