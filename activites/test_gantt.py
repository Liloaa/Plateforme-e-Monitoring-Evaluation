"""V2 : Gantt des étapes (activites/gantt.py)."""
import re
from datetime import date

from django.urls import reverse

from activites.gantt import ROUGE, VERT, gantt
from activites.tests import BaseActivite

AUJ = date(2026, 6, 15)


class GanttTests(BaseActivite):
    def _taches(self):
        return list(self.activite.taches.select_related("etape").order_by("etape__ordre"))

    def test_sans_date_pas_de_gantt(self):
        self.activite.taches.update(date_prevue=None, date_realisation=None)
        self.assertIsNone(gantt(self.activite, AUJ))

    def test_retard_avance_et_attente(self):
        t = self._taches()
        t[0].date_prevue, t[0].date_realisation = date(2026, 3, 1), date(2026, 3, 11)   # 10 j de retard
        t[1].date_prevue, t[1].date_realisation = date(2026, 4, 1), date(2026, 3, 30)   # 2 j d'avance
        t[2].date_prevue = date(2026, 5, 1)                                              # en retard, non réalisée
        for x in t[:3]:
            x.save()
        g = gantt(self.activite, AUJ)
        lignes = {l["libelle"].split(".")[0]: l for l in g["lignes"]}
        a, b, c = (lignes[str(x.etape.ordre)] for x in t[:3])
        self.assertEqual((a["couleur"], a["ecart"]), (ROUGE, "10 j de retard"))
        self.assertEqual((b["couleur"], b["ecart"]), (VERT, "2 j d'avance"))
        self.assertIn("attente", c)
        self.assertEqual(c["ecart"], "45 j de retard")
        self.assertEqual(g["en_retard"], 1)
        self.assertIn("barre", c)  # période prévue depuis l'étape précédente

    def test_page_svg_sans_virgule_decimale(self):
        t = self._taches()[0]
        t.date_prevue = date(2026, 3, 1)
        t.save()
        self.client.force_login(self.agmo)
        html = self.client.get(reverse("fiche_activite", args=[self.activite.code_tom2pro])).content.decode()
        self.assertIn("Gantt des étapes", html)
        svg = html[html.index("<svg viewBox"):html.index("</svg>", html.index("<svg viewBox"))]
        self.assertIsNone(re.search(r'(x|y|cx|cy|x1|x2|y1|y2|width)="\d+,\d', svg))
