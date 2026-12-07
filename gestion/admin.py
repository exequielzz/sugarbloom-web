from django.contrib import admin

from django.contrib import admin
from .models import Cliente, Menu, Cotizacion, Detalle, Evento, PagoAbono

admin.site.register(Cliente)
admin.site.register(Menu)
admin.site.register(Cotizacion)
admin.site.register(Detalle)
admin.site.register(Evento)
admin.site.register(PagoAbono)