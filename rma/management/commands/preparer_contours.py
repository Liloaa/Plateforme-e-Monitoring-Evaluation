"""Prépare les contours des communes et des fokontany pour la carte RMA, à partir du shapefile OCHA
(data.humdata.org/dataset/cod-ab-mdg, fichiers mdg_admin3.* et mdg_admin4.*).

    pip install pyshp shapely        # seulement pour cette commande, pas pour faire tourner e-M&E
    python manage.py preparer_contours chemin/vers/dossier_shp

Écrit, dans static/geo/ :
- communes/<pcode district>.geojson  : les communes d'un district ;
- fokontany/<pcode commune>.geojson  : les fokontany d'une commune.
La carte ne charge que le fichier de ce qu'elle affiche. Les contours sont simplifiés (≈ 100 m pour les communes,
≈ 20 m pour les fokontany) pour rester légers. Le code utilisé est l'ancien P-code (adm3_srcid / adm4_srcid, ex.
MG11102010), celui du fichier mdg_admin_boundaries.xlsx et de la base ; la nouvelle forme MDG.001.001.001 est ignorée.
À relancer seulement si l'OCHA publie un nouveau découpage.
"""
import json
from collections import defaultdict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

NIVEAUX = {
    # niveau : (fichier, champ code, champ nom, champ code du parent, sous-dossier, tolérance en degrés, décimales)
    3: ("mdg_admin3", "adm3_srcid", "adm3_name", "adm2_srcid", "communes", 0.001, 4),
    4: ("mdg_admin4", "adm4_srcid", "adm4_name", "adm3_srcid", "fokontany", 0.0002, 5),
}


class Command(BaseCommand):
    help = "Prépare les contours des communes et fokontany (shapefile OCHA) pour la carte RMA."

    def add_arguments(self, parser):
        parser.add_argument("dossier", help="Dossier contenant mdg_admin3.shp/.dbf/.shx et mdg_admin4.shp/.dbf/.shx")

    def handle(self, dossier, **options):
        try:
            import shapefile
            from shapely.geometry import mapping, shape
        except ImportError:
            raise CommandError("Installez d'abord les outils : pip install pyshp shapely")
        dossier = Path(dossier)
        sortie = Path(settings.BASE_DIR) / "static" / "geo"
        for niveau, (nom, code, libelle, parent, sous_dossier, tolerance, decimales) in NIVEAUX.items():
            if not (dossier / f"{nom}.shp").exists():
                raise CommandError(f"Fichier {nom}.shp introuvable dans {dossier}")
            lecteur = shapefile.Reader(str(dossier / nom), encoding="utf-8")
            groupes = defaultdict(list)
            for forme in lecteur.iterShapeRecords():
                rec = forme.record.as_dict()
                geom = shape(forme.shape.__geo_interface__).simplify(tolerance, preserve_topology=True)
                if geom.is_empty:
                    continue
                g = mapping(geom)
                polys = [g["coordinates"]] if g["type"] == "Polygon" else list(g["coordinates"])
                arrondi = [[[[round(x, decimales), round(y, decimales)] for x, y in anneau] for anneau in poly] for poly in polys]
                groupes[rec[parent]].append({"type": "Feature", "properties": {"pcode": rec[code], "nom": rec[libelle]},
                                             "geometry": {"type": "MultiPolygon", "coordinates": arrondi}})
            cible = sortie / sous_dossier
            cible.mkdir(parents=True, exist_ok=True)
            for ancien in cible.glob("*.geojson"):
                ancien.unlink()
            taille = 0
            for pcode, entites in groupes.items():
                chemin = cible / f"{pcode}.geojson"
                chemin.write_text(json.dumps({"type": "FeatureCollection", "features": entites},
                                             ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                taille += chemin.stat().st_size
            self.stdout.write(self.style.SUCCESS(
                f"{sum(len(e) for e in groupes.values())} {sous_dossier} en {len(groupes)} fichiers "
                f"({taille / 1e6:.1f} Mo) dans static/geo/{sous_dossier}/"))
