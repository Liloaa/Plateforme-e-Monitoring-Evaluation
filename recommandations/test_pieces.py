"""V2 (RG34) : pièces justificatives des recommandations."""
import shutil
import tempfile
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from comptes.models import Utilisateur
from recommandations.models import Axe, Evaluation, PieceJointe, Recommandation
from referentiels.models import Entite, Programme, Responsable

MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA)
class PiecesTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        prog = Programme.objects.create(code="P", libelle="P", date_debut=date(2024, 7, 1), date_fin=date(2026, 12, 31))
        axe = Axe.objects.create(evaluation=Evaluation.objects.create(programme=prog, titre="Éval"), libelle="Axe")
        cp = Responsable.objects.create(code="CP")
        ent, autre = Entite.objects.create(sigle="DLMT"), Entite.objects.create(sigle="DSSB")
        cls.reco = Recommandation.objects.create(axe=axe, numero=3, sous_theme="Stock", lead=cp)
        cls.reco.entites_liees.add(ent)
        mk = lambda u, **kw: Utilisateur.objects.create_user(u, f"{u}@x.mg", "motdepasse123", doit_changer_mdp=False, **kw)
        cls.lead = mk("lead", est_responsable_ucp=True, responsable=cp)
        cls.agmo = mk("agmo", est_agmo=True, entite=ent)
        cls.etranger = mk("etranger", est_agmo=True, entite=autre)

    def _deposer(self, nom="rapport.pdf", contenu=b"%PDF-1.4 essai", **extra):
        return self.client.post(reverse("piece_deposer", args=[self.reco.pk]),
                                {"fichier": SimpleUploadedFile(nom, contenu), "description": "PV", **extra})

    def test_depot_telechargement_et_trace(self):
        self.client.force_login(self.agmo)
        self._deposer()
        pj = PieceJointe.objects.get()
        self.assertEqual((pj.nom_original, pj.deposee_par, pj.taille), ("rapport.pdf", self.agmo, 14))
        self.assertNotIn("rapport", pj.fichier.name)  # nom aléatoire sur le disque
        r = self.client.get(reverse("piece_telecharger", args=[self.reco.pk, pj.pk]))
        self.assertEqual(b"".join(r.streaming_content), b"%PDF-1.4 essai")
        self.assertIn('filename="rapport.pdf"', r["Content-Disposition"])
        self.assertTrue(self.reco.suivis.filter(commentaire__startswith="Pièce jointe ajoutée : rapport.pdf").exists())
        self.assertEqual(self.client.get(reverse("export_recommandations")).status_code, 200)

    def test_refus_type_taille_et_perimetre(self):
        self.client.force_login(self.agmo)
        self._deposer("virus.exe")
        self._deposer("gros.pdf", b"0" * (10 * 1024 * 1024 + 1))
        self.assertEqual(PieceJointe.objects.count(), 0)
        self._deposer()
        pj = PieceJointe.objects.get()
        self.client.force_login(self.etranger)
        self.assertEqual(self.client.get(reverse("piece_telecharger", args=[self.reco.pk, pj.pk])).status_code, 403)

    def test_suppression_par_l_auteur_ou_le_lead(self):
        self.client.force_login(self.lead)
        self._deposer()
        pj = PieceJointe.objects.get()
        self.client.force_login(self.agmo)
        self.client.post(reverse("piece_supprimer", args=[self.reco.pk, pj.pk]))
        self.assertTrue(PieceJointe.objects.exists())  # l'AgMo n'est ni l'auteur ni le Lead
        self.client.force_login(self.lead)
        self.client.post(reverse("piece_supprimer", args=[self.reco.pk, pj.pk]))
        self.assertFalse(PieceJointe.objects.exists())
