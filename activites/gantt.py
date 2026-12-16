"""V2 : Gantt des étapes d'une activité (prévu / réalisé), dessiné en SVG côté serveur.

Les étapes n'ont pas de durée dans Plan-Suivi : chacune a une date prévue et une date de réalisation.
Chaque ligne montre donc :
- une barre claire de la date prévue de l'étape précédente à celle de l'étape (période prévue pour l'étape) ;
- un losange à la date prévue, un rond à la date réalisée (vert si à temps, rouge si en retard) ;
- un trait pointillé rouge de la date prévue à aujourd'hui pour une étape en retard pas encore réalisée.
"""
from datetime import date, timedelta

from referentiels.choix import StatutActivite

LARGEUR, MARGE_G, MARGE_D, LIGNE, HAUT = 900, 250, 110, 26, 44
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
VERT, ROUGE, BLEU, BLEU_CLAIR, GRIS = "#198754", "#dc3545", "#0d6efd", "#cfe2ff", "#6c757d"


def _fr(d):
    return d.strftime("%d/%m/%Y") if d else "—"


def gantt(activite, aujourd_hui=None):
    """Données du dessin, ou None si aucune étape n'a de date."""
    aujourd_hui = aujourd_hui or date.today()
    taches = [t for t in activite.taches.select_related("etape").order_by("etape__ordre")
              # L'étape « Abandonnée » n'apparaît que si elle a eu lieu.
              if t.etape.statut_associe != StatutActivite.ABANDONNEE or t.date_prevue or t.date_realisation]
    dates = [d for t in taches for d in (t.date_prevue, t.date_realisation) if d]
    if not dates:
        return None
    cloturee = activite.statut in (StatutActivite.TERMINEE, StatutActivite.ABANDONNEE)
    debut = min(dates + [aujourd_hui]).replace(day=1)
    fin_brute = max(dates + [aujourd_hui])
    fin = (fin_brute.replace(day=1) + timedelta(days=32)).replace(day=1)  # début du mois suivant
    jours = max((fin - debut).days, 1)
    utile = LARGEUR - MARGE_G - MARGE_D
    x = lambda d: round(MARGE_G + (d - debut).days / jours * utile, 1)

    # Graduations : chaque mois, ou un mois sur deux / trois si la période est longue.
    pas = 1 if jours <= 400 else 2 if jours <= 800 else 3
    graduations, m = [], debut
    while m <= fin:
        if (m.month - 1) % pas == 0:
            # Trait au début du mois, nom du mois au milieu de la période affichée par le trait suivant.
            milieu = min(m + timedelta(days=15 * pas), fin)
            graduations.append({"x": x(m), "x_texte": x(milieu),
                                "texte": MOIS[m.month - 1] + (f" {m.year}" if m.month == 1 or not graduations else ""),
                                "ancre": "middle"})
        m = (m + timedelta(days=32)).replace(day=1)

    lignes, prec_prevue = [], None
    for i, t in enumerate(taches):
        y = HAUT + i * LIGNE + LIGNE / 2
        p, r = t.date_prevue, t.date_realisation
        retard = t.retard_jours(aujourd_hui) if p else None
        en_retard = bool(p and not r and p < aujourd_hui and not cloturee)
        ligne = {"y": y, "y_texte": y + 4, "y_fond": y - LIGNE / 2, "y_barre": y - 5, "libelle": f"{t.etape.ordre}. {t.etape.libelle}",
                 "court": (f"{t.etape.ordre}. {t.etape.libelle}")[:38] + ("…" if len(t.etape.libelle) > 35 else ""),
                 "paire": i % 2 == 0, "sans_date": not (p or r)}
        if p:
            ligne["px"] = x(p)
            ligne["losange"] = f"{x(p)},{y - 6} {x(p) + 6},{y} {x(p)},{y + 6} {x(p) - 6},{y}"
            if prec_prevue and prec_prevue < p:
                ligne["barre"] = {"x": x(prec_prevue), "l": round(x(p) - x(prec_prevue), 1)}
            prec_prevue = max(prec_prevue or p, p)
        if r:
            ligne["rx"] = x(r)
            ligne["couleur"] = GRIS if not p else ROUGE if r > p else VERT
        if p and r and r != p:
            ligne["lien"] = {"x1": min(x(p), x(r)), "x2": max(x(p), x(r)), "couleur": ligne["couleur"]}
        if en_retard:
            ligne["attente"] = {"x1": x(p), "x2": x(aujourd_hui)}
        if retard is not None and (r or en_retard):
            ligne["ecart"] = (f"{retard} j de retard" if retard > 0 else "à temps" if retard == 0 else f"{-retard} j d'avance")
        ligne["bulle"] = (f"{t.etape.libelle} — prévu : {_fr(p)} ; réalisé : {_fr(r)}"
                          + (f" ; {ligne['ecart']}" if "ecart" in ligne else "")
                          + (f" — {t.observation}" if t.observation else ""))
        lignes.append(ligne)

    hauteur = HAUT + len(lignes) * LIGNE + 8
    return {
        "largeur": LARGEUR, "hauteur": hauteur, "marge_g": MARGE_G, "x_fin": LARGEUR - 6, "x_zone": LARGEUR - MARGE_D,
        "graduations": graduations, "lignes": lignes,
        "aujourdhui": {"x": x(aujourd_hui), "texte": _fr(aujourd_hui)},
        "en_retard": sum(1 for l in lignes if "attente" in l),
        "couleurs": {"vert": VERT, "rouge": ROUGE, "bleu": BLEU, "bleu_clair": BLEU_CLAIR, "gris": GRIS},
    }
