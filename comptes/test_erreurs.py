"""Pages d'erreur en français (production, DEBUG=0) et journal des erreurs serveur."""
from django.test import Client, TestCase, override_settings
from django.urls import path


def plante(request):
    raise RuntimeError("panne de test")


urlpatterns = [path("plante/", plante)]


@override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver"])
class PagesErreur(TestCase):
    def test_404_en_francais(self):
        r = self.client.get("/page-qui-n-existe-pas/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "Page introuvable", status_code=404)
        self.assertContains(r, "Retour à l'accueil", status_code=404)

    @override_settings(ROOT_URLCONF="comptes.test_erreurs")
    def test_500_en_francais_et_journalisee(self):
        c = Client(raise_request_exception=False)
        with self.assertLogs("django.request", level="ERROR") as journal:
            r = c.get("/plante/")
        self.assertEqual(r.status_code, 500)
        self.assertContains(r, "Erreur du serveur", status_code=500)
        self.assertIn("panne de test", "\n".join(journal.output))

    def test_formulaire_expire_csrf(self):
        c = Client(enforce_csrf_checks=True)
        r = c.post("/compte/connexion/", {"username": "x", "password": "y"})
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "Formulaire expiré", status_code=403)
