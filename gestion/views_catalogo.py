from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Q
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import Menu
from .forms import MenuForm


def es_admin(user):
    return user.is_staff or user.is_superuser


@login_required
def vista_catalogo(request):
    productos = Menu.objects.all().order_by("nombre_producto")

    busqueda = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "disponibles")

    if busqueda:
        productos = productos.filter(
            Q(nombre_producto__icontains=busqueda)
            | Q(categoria__icontains=busqueda)
            | Q(descripcion__icontains=busqueda)
        )

    if estado == "disponibles":
        productos = productos.filter(estado_producto=True)

    elif estado == "no_disponibles":
        productos = productos.filter(estado_producto=False)

    elif estado != "todos":
        estado = "disponibles"
        productos = productos.filter(estado_producto=True)

    return render(request, "catalogo.html", {
        "productos": productos,
        "busqueda": busqueda,
        "estado_seleccionado": estado,
        "puede_editar": es_admin(request.user),
    })


@login_required
@user_passes_test(es_admin, login_url="catalogo")
def crear_producto(request):

    if request.method == "POST":
        formulario = MenuForm(request.POST)

        if formulario.is_valid():
            producto = formulario.save()

            messages.success(
                request,
                f"Producto '{producto.nombre_producto}' creado correctamente."
            )

            return redirect("catalogo")

    else:
        formulario = MenuForm()

    return render(request, "formulario_menu.html", {
        "formulario": formulario,
        "titulo": "Nuevo producto o servicio",
    })


@login_required
@user_passes_test(es_admin, login_url="catalogo")
def editar_producto(request, menu_id):

    producto = get_object_or_404(Menu, pk=menu_id)

    if request.method == "POST":
        formulario = MenuForm(
            request.POST,
            instance=producto
        )

        if formulario.is_valid():
            formulario.save()

            messages.success(
                request,
                "Producto actualizado correctamente."
            )

            return redirect("catalogo")

    else:
        formulario = MenuForm(instance=producto)

    return render(request, "formulario_menu.html", {
        "formulario": formulario,
        "titulo": "Editar producto o servicio",
        "producto": producto,
    })


@login_required
@user_passes_test(es_admin, login_url="catalogo")
@require_POST
def cambiar_estado_producto(request, menu_id):
    producto = get_object_or_404(Menu, pk=menu_id)
    producto.estado_producto = not producto.estado_producto
    producto.save(update_fields=["estado_producto"])

    if producto.estado_producto:
        messages.success(
            request,
            f"'{producto.nombre_producto}' ahora está disponible para nuevas cotizaciones."
        )
    else:
        messages.success(
            request,
            f"'{producto.nombre_producto}' ya no está disponible para nuevas cotizaciones."
        )

    filtros = {
        "q": request.POST.get("q", "").strip(),
        "estado": "disponibles" if producto.estado_producto else "no_disponibles",
    }
    return redirect(f"{reverse('catalogo')}?{urlencode(filtros)}")