from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.cache import never_cache
from .models import Cliente, Menu, Cotizacion, Detalle, Evento


def es_admin(user):
    return user.is_staff or user.is_superuser


@login_required
def vista_cotizaciones(request):
    return _render_vista_cotizaciones(request)


def _render_vista_cotizaciones(request, cotizacion_edicion=None):
    cotizaciones = Cotizacion.objects.select_related('cliente', 'evento').order_by('-id')
    busqueda = request.GET.get('q', '').strip()
    estado = request.GET.get('estado', 'todas')

    if busqueda:
        cotizaciones = cotizaciones.filter(
            Q(codigo__icontains=busqueda)
            | Q(cliente__nombre__icontains=busqueda)
        )

    if estado == 'pendiente':
        cotizaciones = cotizaciones.filter(estado_cotizacion='PENDIENTE')
    elif estado == 'aprobada':
        cotizaciones = cotizaciones.filter(estado_cotizacion='APROBADA')
    elif estado == 'rechazada':
        cotizaciones = cotizaciones.filter(estado_cotizacion='RECHAZADA')
    else:
        estado = 'todas'

    productos = Menu.objects.filter(estado_producto=True)
    if cotizacion_edicion:
        productos = Menu.objects.filter(
            Q(estado_producto=True)
            | Q(pk__in=cotizacion_edicion.detalles.values('menu_id'))
        ).distinct()

    return render(request, 'cotizaciones.html', {
        'cotizaciones': cotizaciones,
        'productos': productos,
        'puede_editar': es_admin(request.user),
        'cotizacion_edicion': cotizacion_edicion,
        'busqueda': busqueda,
        'estado_seleccionado': estado,
    })


@login_required
@user_passes_test(es_admin, login_url='cotizaciones')
@transaction.atomic
def crear_cotizacion(request):
    if request.method != 'POST':
        return redirect('cotizaciones')

    nombre = request.POST.get('nombre', '').strip()
    contacto = request.POST.get('contacto', '').strip()
    tipo_cliente = request.POST.get('tipo_cliente', 'PARTICULAR')
    fecha_evento = request.POST.get('fecha_evento', '').strip()
    hora_entrega = request.POST.get('hora_entrega', '15:00').strip()
    direccion = request.POST.get('direccion', '').strip()
    observaciones = request.POST.get('observaciones', '').strip()

    menu_ids = request.POST.getlist('menu_id[]')
    cantidades = request.POST.getlist('cantidad[]')

    # Validación de campos obligatorios
    if not nombre or not contacto or not fecha_evento or not direccion:
        messages.error(request, 'Completa todos los campos obligatorios.')
        return redirect('cotizaciones')

    # Filtrar ítems válidos (> 0)
    items_validos = []
    for m_id, cant_str in zip(menu_ids, cantidades):
        try:
            cant = int(cant_str)
            if cant <= 0:
                messages.error(request, 'La cantidad debe ser mayor a cero.')
                return redirect('cotizaciones')
            producto = get_object_or_404(Menu, id=m_id)
            items_validos.append((producto, cant))
        except (ValueError, TypeError):
            continue

    if not items_validos:
        messages.error(request, 'Agrega al menos un producto válido a la cotización.')
        return redirect('cotizaciones')

    # Crear o recuperar cliente
    cliente, _ = Cliente.objects.get_or_create(
        nombre=nombre,
        defaults={
            'correo': contacto if '@' in contacto else '',
            'telefono': contacto if '@' not in contacto else '',
            'tipo_cliente': tipo_cliente,
        }
    )
    cliente.tipo_cliente = tipo_cliente
    cliente.save()

    correlativo = Cotizacion.objects.count() + 1
    codigo = f"COT-{timezone.now().year}-{correlativo:03d}"

    cotizacion = Cotizacion.objects.create(
        codigo=codigo,
        cliente=cliente,
        estado_cotizacion='PENDIENTE',
        fecha_evento=fecha_evento,
        hora_entrega=hora_entrega,
        direccion_entrega=direccion,
        observaciones=observaciones,
    )

    # Guardar detalles congelando precio histórico (PI-02)
    for producto, cant in items_validos:
        Detalle.objects.create(
            cotizacion=cotizacion,
            menu=producto,
            cantidad_raciones=cant,
            precio_unitario_aplicado=producto.precio_unitario,
            subtotal=producto.precio_unitario * cant,
        )

    cotizacion.recalcular_totales()

    # Si presionó "Aprobar y Agendar", traspasa directo a Evento (PI-01)
    if request.POST.get('accion') == 'aprobar':
        cotizacion.estado_cotizacion = 'APROBADA'
        cotizacion.save()
        Evento.objects.create(
            cotizacion=cotizacion,
            fecha_evento=fecha_evento,
            hora_entrega=hora_entrega,
            direccion_entrega=direccion,
            observaciones=observaciones,
            estado_evento='AGENDADO',
        )
        messages.success(request, f'Cotización {codigo} aprobada y agendada automáticamente.')
        return redirect('agenda')

    messages.success(request, f'Cotización {codigo} guardada como pendiente.')
    return redirect('cotizaciones')


@login_required
@user_passes_test(es_admin, login_url='cotizaciones')
@never_cache
@transaction.atomic
def editar_cotizacion(request, cotizacion_id):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related('cliente').prefetch_related('detalles__menu'),
        id=cotizacion_id,
    )
    if cotizacion.estado_cotizacion != 'PENDIENTE':
        evento = Evento.objects.filter(cotizacion_id=cotizacion.id).first()
        if cotizacion.estado_cotizacion == 'APROBADA' and evento:
            messages.info(
                request,
                f'La cotización {cotizacion.codigo} ya fue aprobada y agendada.'
            )
            return redirect('detalle_evento', evento_id=evento.id)

        messages.info(request, 'Solo se pueden editar cotizaciones pendientes.')
        return redirect('cotizaciones')

    if request.method != 'POST':
        return _render_vista_cotizaciones(request, cotizacion)

    nombre = request.POST.get('nombre', '').strip()
    contacto = request.POST.get('contacto', '').strip()
    tipo_cliente = request.POST.get('tipo_cliente', 'PARTICULAR')
    fecha_evento = request.POST.get('fecha_evento', '').strip()
    hora_entrega = request.POST.get('hora_entrega', '15:00').strip()
    direccion = request.POST.get('direccion', '').strip()
    observaciones = request.POST.get('observaciones', '').strip()
    menu_ids = request.POST.getlist('menu_id[]')
    cantidades = request.POST.getlist('cantidad[]')

    if not nombre or not contacto or not fecha_evento or not direccion:
        messages.error(request, 'Completa todos los campos obligatorios.')
        return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)

    items_validos = []
    for menu_id, cantidad_str in zip(menu_ids, cantidades):
        try:
            cantidad = int(cantidad_str)
            if cantidad <= 0:
                messages.error(request, 'La cantidad debe ser mayor a cero.')
                return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)
            producto = get_object_or_404(Menu, id=menu_id)
            items_validos.append((producto, cantidad))
        except (ValueError, TypeError):
            continue

    if not items_validos:
        messages.error(request, 'Agrega al menos un producto válido a la cotización.')
        return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)

    cliente_actual = cotizacion.cliente
    correo = contacto if '@' in contacto else ''
    telefono = contacto if '@' not in contacto else ''
    contacto_actual = cliente_actual.correo or cliente_actual.telefono
    if (
        nombre != cliente_actual.nombre
        or contacto != contacto_actual
        or tipo_cliente != cliente_actual.tipo_cliente
    ):
        cliente, _ = Cliente.objects.get_or_create(
            nombre=nombre,
            correo=correo,
            telefono=telefono,
            tipo_cliente=tipo_cliente,
        )
        cotizacion.cliente = cliente

    cotizacion.fecha_evento = fecha_evento
    cotizacion.hora_entrega = hora_entrega
    cotizacion.direccion_entrega = direccion
    cotizacion.observaciones = observaciones
    cotizacion.save()

    precios_historicos = {
        detalle.menu_id: detalle.precio_unitario_aplicado
        for detalle in cotizacion.detalles.all()
    }
    cotizacion.detalles.all().delete()
    for producto, cantidad in items_validos:
        precio = precios_historicos.get(producto.id, producto.precio_unitario)
        Detalle.objects.create(
            cotizacion=cotizacion,
            menu=producto,
            cantidad_raciones=cantidad,
            precio_unitario_aplicado=precio,
            subtotal=precio * cantidad,
        )

    cotizacion.recalcular_totales()
    if request.POST.get('accion') == 'aprobar':
        cotizacion.estado_cotizacion = 'APROBADA'
        cotizacion.save(update_fields=['estado_cotizacion'])
        Evento.objects.update_or_create(
            cotizacion=cotizacion,
            defaults={
                'fecha_evento': fecha_evento,
                'hora_entrega': hora_entrega,
                'direccion_entrega': direccion,
                'observaciones': observaciones,
                'estado_evento': 'AGENDADO',
            },
        )
        messages.success(
            request,
            f'Cotización {cotizacion.codigo} aprobada y agendada automáticamente.'
        )
        return redirect('agenda')

    messages.success(request, f'Cotización {cotizacion.codigo} actualizada correctamente.')
    return redirect('cotizaciones')


@login_required
def vista_catalogo(request):
    productos = Menu.objects.all().order_by('id')
    return render(request, 'catalogo.html', {
        'productos': productos,
        'puede_editar': es_admin(request.user),
    })


@login_required
@user_passes_test(es_admin, login_url='catalogo')
def actualizar_precio_catalogo(request, menu_id):
    if request.method == 'POST':
        producto = get_object_or_404(Menu, id=menu_id)
        try:
            nuevo_precio = int(request.POST.get('precio_unitario', 0))
            if nuevo_precio > 0:
                producto.precio_unitario = nuevo_precio
                producto.save()
                messages.success(
                    request,
                    f'Precio actualizado a ${nuevo_precio:,}. Cotizaciones emitidas conservan su valor histórico.'
                )
            else:
                messages.error(request, 'El precio debe ser mayor a $0.')
        except ValueError:
            messages.error(request, 'Ingresa un monto numérico válido.')
    return redirect('catalogo')