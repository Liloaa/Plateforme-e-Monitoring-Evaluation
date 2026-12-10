from django.contrib import admin

from . import models

for m in (models.Programme, models.Module, models.Intervention, models.GroupeCout, models.ElementCout,
          models.TypeActivite, models.EtapeReference, models.Entite, models.Responsable, models.Parametre):
    admin.site.register(m)
