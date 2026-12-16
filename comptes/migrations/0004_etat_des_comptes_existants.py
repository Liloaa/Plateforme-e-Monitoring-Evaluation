"""Les comptes déjà actifs (createsuperuser, comptes d'essai) passent à l'état « Actif »."""
from django.db import migrations


def actifs(apps, schema_editor):
    Utilisateur = apps.get_model("comptes", "Utilisateur")
    Utilisateur.objects.filter(is_active=True).exclude(etat="Actif").update(etat="Actif")


class Migration(migrations.Migration):
    dependencies = [("comptes", "0003_securite")]
    operations = [migrations.RunPython(actifs, migrations.RunPython.noop)]
