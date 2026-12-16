from django import forms
from django.core.exceptions import ValidationError

from .models import Menu


class MenuForm(forms.ModelForm):

    class Meta:
        model = Menu
        fields = [
            "nombre_producto",
            "categoria",
            "descripcion",
            "precio_unitario",
        ]

        labels = {
            "nombre_producto": "Nombre del producto o servicio *",
            "categoria": "Categoría",
            "descripcion": "Descripción",
            "precio_unitario": "Precio unitario (CLP) *",
        }

        widgets = {
            "nombre_producto": forms.TextInput(attrs={
                "placeholder": "Ej. Coffee Break Ejecutivo",
            }),
            "categoria": forms.TextInput(attrs={
                "placeholder": "Ej. Banquetería",
            }),
            "descripcion": forms.Textarea(attrs={
                "rows": 3,
                "placeholder": "Descripción del producto o servicio",
            }),
            "precio_unitario": forms.NumberInput(attrs={
                "min": 1,
                "step": 1,
                "placeholder": "Ej. 15000",
            }),
        }

    def clean_nombre_producto(self):
        nombre = self.cleaned_data["nombre_producto"].strip()

        productos = Menu.objects.filter(
            nombre_producto__iexact=nombre
        )

        if self.instance.pk:
            productos = productos.exclude(pk=self.instance.pk)

        if productos.exists():
            raise ValidationError(
                "Ya existe un producto con ese nombre."
            )

        return nombre

    def clean_precio_unitario(self):
        precio = self.cleaned_data["precio_unitario"]

        if precio <= 0:
            raise ValidationError(
                "El precio debe ser mayor a cero."
            )

        return precio