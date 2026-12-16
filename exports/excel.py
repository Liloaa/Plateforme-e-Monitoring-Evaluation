"""Mise en forme commune des exports Excel (openpyxl, déjà utilisé pour les imports)."""
import io
from datetime import date, datetime
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BLEU = "1F3A5F"
# Code couleur officiel des taux (cahier des charges, ch. 8), comme à l'écran : (fond, texte).
def _couleur_taux(v):
    if v < 0.30:
        return "FF0000", "FFFFFF"
    if v < 0.60:
        return "FFC000", "191919"
    if v <= 0.95:
        return "0070C0", "FFFFFF"
    return "00B050", "FFFFFF"


FIN = Side(style="thin", color="D0D7DE")

# Types de colonnes : texte, nombre, montant, taux (0..1), date, entier, long (texte avec retours à la ligne).
FORMATS = {"montant": "#,##0.00", "taux": "0.0%", "date": "DD/MM/YYYY", "entier": "#,##0", "nombre": "#,##0.##"}
LARGEURS = {"montant": 15, "taux": 11, "date": 12, "entier": 11, "nombre": 12, "texte": 18, "long": 50}


def classeur():
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def _valeur(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime):
        return timezone.localtime(v).replace(tzinfo=None) if timezone.is_aware(v) else v
    return v


def feuille(wb, titre, colonnes, lignes, entete=None, total=None):
    """colonnes : [(libellé, type[, largeur])] ; lignes : listes de valeurs ; entete : lignes de contexte
    au-dessus du tableau (titre, filtres, date d'export) ; total : ligne de total (mise en gras)."""
    ws = wb.create_sheet(titre[:31])
    r = 1
    for i, texte in enumerate(entete or []):
        ws.cell(r, 1, texte).font = Font(bold=(i == 0), size=13 if i == 0 else 10, color=None if i == 0 else "666666")
        r += 1
    if entete:
        r += 1
    debut = r
    for j, col in enumerate(colonnes, start=1):
        c = ws.cell(r, j, col[0])
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=BLEU)
        c.alignment = Alignment(wrap_text=True, vertical="center")
        c.border = Border(top=FIN, bottom=FIN, left=FIN, right=FIN)
        type_ = col[1]
        ws.column_dimensions[get_column_letter(j)].width = col[2] if len(col) > 2 else LARGEURS.get(type_, 16)
    ws.row_dimensions[r].height = 32
    for ligne in lignes:
        r += 1
        for j, (v, col) in enumerate(zip(ligne, colonnes), start=1):
            c = ws.cell(r, j, _valeur(v))
            if col[1] in FORMATS:
                c.number_format = FORMATS[col[1]]
            c.alignment = Alignment(vertical="top", wrap_text=col[1] == "long")
            c.border = Border(bottom=FIN)
            if col[1] == "taux" and isinstance(c.value, (int, float)):
                fond, texte = _couleur_taux(c.value)
                c.fill = PatternFill("solid", fgColor=fond)
                c.font = Font(color=texte)
    if total:
        r += 1
        for j, (v, col) in enumerate(zip(total, colonnes), start=1):
            c = ws.cell(r, j, _valeur(v))
            c.font = Font(bold=True)
            c.fill = PatternFill("solid", fgColor="EEF2F6")
            if col[1] in FORMATS:
                c.number_format = FORMATS[col[1]]
    ws.freeze_panes = ws.cell(debut + 1, 1)
    if lignes:
        ws.auto_filter.ref = f"A{debut}:{get_column_letter(len(colonnes))}{debut + len(lignes)}"
    ws.sheet_view.zoomScale = 90
    return ws


def contexte(titre, request, filtres=None):
    """Lignes d'en-tête : titre, filtres appliqués, auteur et date de l'export."""
    lignes = [titre]
    actifs = [f"{k} : {v}" for k, v in (filtres or {}).items() if v not in (None, "", [])]
    lignes.append("Filtres : " + (" · ".join(actifs) if actifs else "aucun (tout votre périmètre)"))
    u = request.user
    lignes.append(f"Exporté de e-M&E le {timezone.localtime():%d/%m/%Y à %H:%M} par {u.get_full_name() or u.username}")
    return lignes


def reponse(wb, nom):
    tampon = io.BytesIO()
    wb.save(tampon)
    r = HttpResponse(tampon.getvalue(),
                     content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    r["Content-Disposition"] = f'attachment; filename="e-ME_{nom}_{date.today():%Y-%m-%d}.xlsx"'
    return r
