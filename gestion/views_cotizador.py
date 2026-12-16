from datetime import datetime, timedelta
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_time
from django.views.decorators.cache import never_cache
from .models import (
    Cliente,
    Menu,
    Cotizacion,
    Detalle,
    Evento,
    ModificacionCotizacion,
)


def es_admin(user):
    return user.is_staff or user.is_superuser


def fecha_entrega_menor_a_48_horas(fecha_evento, hora_entrega):
    fecha_hora_entrega = timezone.make_aware(
        datetime.combine(fecha_evento, hora_entrega),
        timezone.get_current_timezone(),
    )
    return fecha_hora_entrega - timezone.now() < timedelta(hours=48)


def _leer_contacto(request, cliente_actual=None):
    if 'telefono' in request.POST or 'correo' in request.POST:
        return (
            request.POST.get('telefono', '').strip(),
            request.POST.get('correo', '').strip(),
        )

    contacto_anterior = request.POST.get('contacto', '').strip()
    if '@' in contacto_anterior:
        telefono = cliente_actual.telefono if cliente_actual else ''
        return telefono, contacto_anterior

    correo = cliente_actual.correo if cliente_actual else ''
    return contacto_anterior, correo


def _validar_limites_cotizacion(nombre, telefono, correo, direccion, observaciones):
    errores = {}
    limites = [
        ('nombre', nombre, Cliente.MAX_NOMBRE, 'El nombre'),
        ('telefono', telefono, Cliente.MAX_TELEFONO, 'El WhatsApp'),
        ('correo', correo, Cliente.MAX_CORREO, 'El correo'),
        ('direccion', direccion, Cotizacion.MAX_DIRECCION, 'La dirección'),
        (
            'observaciones',
            observaciones,
            Cotizacion.MAX_OBSERVACIONES,
            'Las observaciones logísticas',
        ),
    ]
    for campo, valor, limite, etiqueta in limites:
        if len(valor) > limite:
            errores[campo] = f'{etiqueta} no puede superar los {limite} caracteres.'
    if not telefono and not correo:
        errores['contacto'] = 'Ingresa al menos un WhatsApp o un correo electrónico.'
    return errores


@login_required
def vista_cotizaciones(request):
    return _render_vista_cotizaciones(request)


@login_required
def detalle_cotizacion(request, cotizacion_id):
    cotizacion = get_object_or_404(
        Cotizacion.objects.select_related(
            'cliente',
            'usuario_cierre',
        ).prefetch_related(
            'modificaciones__usuario',
        ),
        id=cotizacion_id,
    )
    detalles = list(cotizacion.detalles.select_related('menu').order_by('id'))
    evento = (
        Evento.objects.filter(cotizacion=cotizacion)
        .prefetch_related('pagos')
        .first()
    )
    fecha_entrega = evento.fecha_evento if evento else cotizacion.fecha_evento
    hora_entrega = evento.hora_entrega if evento else cotizacion.hora_entrega
    direccion_entrega = (
        evento.direccion_entrega if evento else cotizacion.direccion_entrega
    )
    total_abonado = evento.total_abonado if evento else 0
    saldo_pendiente = evento.saldo_pendiente if evento else 0
    whatsapp_datos = {
        'codigo': cotizacion.codigo,
        'nombre': cotizacion.cliente.nombre,
        'tipo_cliente': cotizacion.cliente.tipo_cliente,
        'estado': cotizacion.estado_cotizacion,
        'fecha': fecha_entrega.isoformat() if fecha_entrega else '',
        'hora': hora_entrega.strftime('%H:%M') if hora_entrega else '',
        'direccion': direccion_entrega,
        'productos': [
            {
                'nombre': detalle.nombre_producto_aplicado or detalle.menu.nombre_producto,
                'cantidad': detalle.cantidad_raciones,
                'precio_unitario': detalle.precio_unitario_aplicado,
                'subtotal': detalle.subtotal,
            }
            for detalle in detalles
        ],
        'subtotal': cotizacion.subtotal,
        'iva': cotizacion.iva,
        'total': cotizacion.monto_total,
        'total_abonado': total_abonado,
        'saldo_pendiente': saldo_pendiente,
    }

    return render(request, 'detalle_cotizacion.html', {
        'cotizacion': cotizacion,
        'detalles': detalles,
        'evento': evento,
        'fecha_entrega': fecha_entrega,
        'hora_entrega': hora_entrega,
        'direccion_entrega': direccion_entrega,
        'total_abonado': total_abonado,
        'saldo_pendiente': saldo_pendiente,
        'puede_editar': es_admin(request.user),
        'puede_copiar_whatsapp': (
            cotizacion.estado_cotizacion == 'PENDIENTE'
            or cotizacion.estado_cotizacion == 'APROBADA' and evento is not None
        ),
        'whatsapp_datos': whatsapp_datos,
    })


def _render_vista_cotizaciones(
    request,
    cotizacion_edicion=None,
    field_errors=None,
    form_data=None,
):
    cotizaciones = (
        Cotizacion.objects.select_related('cliente', 'evento')
        .prefetch_related('evento__pagos')
        .order_by('-id')
    )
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
    elif estado == 'cancelada':
        cotizaciones = cotizaciones.filter(estado_cotizacion='CANCELADA')
    else:
        estado = 'todas'

    productos = Menu.objects.filter(
        estado_producto=True,
        visible_en_catalogo=True,
    )
    if cotizacion_edicion:
        productos = Menu.objects.filter(
            Q(estado_producto=True, visible_en_catalogo=True)
            | Q(pk__in=cotizacion_edicion.detalles.values('menu_id'))
        ).distinct()

    return render(request, 'cotizaciones.html', {
        'cotizaciones': cotizaciones,
        'productos': productos,
        'puede_editar': es_admin(request.user),
        'cotizacion_edicion': cotizacion_edicion,
        'busqueda': busqueda,
        'estado_seleccionado': estado,
        'fecha_minima': timezone.localdate(),
        'field_errors': field_errors or {},
        'form_data': form_data,
        'abrir_modal_creacion': bool(field_errors and not cotizacion_edicion),
    })


@login_required
@user_passes_test(es_admin, login_url='cotizaciones')
@transaction.atomic
def cerrar_cotizacion(request, cotizacion_id):
    if request.method != 'POST':
        return redirect('detalle_cotizacion', cotizacion_id=cotizacion_id)

    cotizacion = get_object_or_404(
        Cotizacion.objects.select_for_update(),
        id=cotizacion_id,
    )
    accion = request.POST.get('accion', '')
    motivo = request.POST.get('motivo', '').strip()
    if not motivo or len(motivo) > 500:
        messages.error(request, 'Ingresa un motivo de hasta 500 caracteres.')
        return redirect('detalle_cotizacion', cotizacion_id=cotizacion.id)

    if accion == 'RECHAZAR':
        if cotizacion.estado_cotizacion != 'PENDIENTE':
            messages.error(request, 'Solo se pueden rechazar cotizaciones pendientes.')
            return redirect('detalle_cotizacion', cotizacion_id=cotizacion.id)
        nuevo_estado = 'RECHAZADA'
        resolucion_abonos = ''
        evento = None
    elif accion == 'CANCELAR':
        if cotizacion.estado_cotizacion != 'APROBADA':
            messages.error(request, 'Solo se pueden cancelar cotizaciones aprobadas.')
            return redirect('detalle_cotizacion', cotizacion_id=cotizacion.id)
        evento = get_object_or_404(
            Evento.objects.select_for_update(),
            cotizacion_id=cotizacion.id,
        )
        total_abonado = evento.total_abonado
        resolucion_abonos = request.POST.get('resolucion_abonos', '').strip()
        if total_abonado and request.POST.get('confirmar_abonos') != 'si':
            messages.error(
                request,
                'Confirma que revisarás la resolución de los abonos antes de cancelar.',
            )
            return redirect('detalle_cotizacion', cotizacion_id=cotizacion.id)
        if total_abonado and not resolucion_abonos:
            messages.error(
                request,
                'Ingresa el plan de resolución para los abonos registrados.',
            )
            return redirect('detalle_cotizacion', cotizacion_id=cotizacion.id)
        nuevo_estado = 'CANCELADA'
    else:
        messages.error(request, 'La acción solicitada no es válida.')
        return redirect('detalle_cotizacion', cotizacion_id=cotizacion.id)

    fecha_cierre = timezone.now()
    cotizacion.estado_cotizacion = nuevo_estado
    cotizacion.motivo_cierre = motivo
    cotizacion.resolucion_abonos = resolucion_abonos
    cotizacion.fecha_cierre = fecha_cierre
    cotizacion.usuario_cierre = request.user
    cotizacion.save(update_fields=[
        'estado_cotizacion',
        'motivo_cierre',
        'resolucion_abonos',
        'fecha_cierre',
        'usuario_cierre',
    ])

    if evento:
        evento.estado_evento = 'CANCELADO'
        evento.save(update_fields=['estado_evento'])

    messages.success(
        request,
        f'Cotización {cotizacion.codigo} '
        f'{"rechazada" if nuevo_estado == "RECHAZADA" else "cancelada"}.',
    )
    return redirect('detalle_cotizacion', cotizacion_id=cotizacion.id)


@login_required
@user_passes_test(es_admin, login_url='cotizaciones')
@transaction.atomic
def crear_cotizacion(request):
    if request.method != 'POST':
        return redirect('cotizaciones')

    nombre = request.POST.get('nombre', '').strip()
    telefono, correo = _leer_contacto(request)
    tipo_cliente = request.POST.get('tipo_cliente', 'PARTICULAR')
    try:
        fecha_evento = parse_date(request.POST.get('fecha_evento', '').strip())
    except ValueError:
        fecha_evento = None
    try:
        hora_entrega = parse_time(request.POST.get('hora_entrega', '15:00').strip())
    except ValueError:
        hora_entrega = None
    direccion = request.POST.get('direccion', '').strip()
    observaciones = request.POST.get('observaciones', '').strip()

    menu_ids = request.POST.getlist('menu_id[]')
    cantidades = request.POST.getlist('cantidad[]')

    # Validación de campos obligatorios
    if not nombre or not fecha_evento or not direccion:
        messages.error(request, 'Completa todos los campos obligatorios.')
        return redirect('cotizaciones')
    field_errors = _validar_limites_cotizacion(
        nombre,
        telefono,
        correo,
        direccion,
        observaciones,
    )
    if field_errors:
        return _render_vista_cotizaciones(
            request,
            field_errors=field_errors,
            form_data={
                **request.POST.dict(),
                'telefono': telefono,
                'correo': correo,
            },
        )
    if fecha_evento < timezone.localdate():
        messages.error(request, 'La fecha de entrega no puede ser anterior a hoy.')
        return redirect('cotizaciones')
    if not hora_entrega:
        messages.error(request, 'Ingresa una hora de entrega válida.')
        return redirect('cotizaciones')
    if (
        fecha_entrega_menor_a_48_horas(fecha_evento, hora_entrega)
        and request.POST.get('confirmar_poca_anticipacion') != 'si'
    ):
        messages.error(
            request,
            'La entrega es con menos de 48 horas de anticipación. Confirma que puedes preparar el pedido.',
        )
        return redirect('cotizaciones')

    # Filtrar ítems válidos (> 0)
    cantidades_por_producto = {}
    productos_por_id = {}
    for m_id, cant_str in zip(menu_ids, cantidades):
        try:
            cant = int(cant_str)
            if cant <= 0:
                messages.error(request, 'La cantidad debe ser mayor a cero.')
                return redirect('cotizaciones')
            if cant > Detalle.MAX_CANTIDAD_PRODUCTO:
                messages.error(request, 'La cantidad máxima por producto es 99.')
                return redirect('cotizaciones')
            producto_id = int(m_id)
            producto = Menu.objects.filter(
                id=producto_id,
                estado_producto=True,
                visible_en_catalogo=True,
            ).first()
            if producto is None:
                messages.error(request, 'Uno de los productos ya no está disponible para cotizar.')
                return redirect('cotizaciones')
            productos_por_id[producto.id] = producto
            nueva_cantidad = (
                cantidades_por_producto.get(producto.id, 0) + cant
            )
            if nueva_cantidad > Detalle.MAX_CANTIDAD_PRODUCTO:
                messages.error(request, 'La cantidad máxima por producto es 99.')
                return redirect('cotizaciones')
            cantidades_por_producto[producto.id] = nueva_cantidad
        except (ValueError, TypeError):
            continue

    items_validos = [
        (productos_por_id[producto_id], cantidad)
        for producto_id, cantidad in cantidades_por_producto.items()
    ]
    if not items_validos:
        messages.error(request, 'Agrega al menos un producto válido a la cotización.')
        return redirect('cotizaciones')

    # Crear o recuperar cliente
    cliente, creado = Cliente.objects.get_or_create(
        nombre=nombre,
        defaults={
            'correo': correo,
            'telefono': telefono,
            'tipo_cliente': tipo_cliente,
        }
    )
    if not creado:
        if telefono:
            cliente.telefono = telefono
        if correo:
            cliente.correo = correo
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
    telefono, correo = _leer_contacto(request, cotizacion.cliente)
    tipo_cliente = request.POST.get('tipo_cliente', 'PARTICULAR')
    try:
        fecha_evento = parse_date(request.POST.get('fecha_evento', '').strip())
    except ValueError:
        fecha_evento = None
    try:
        hora_entrega = parse_time(request.POST.get('hora_entrega', '15:00').strip())
    except ValueError:
        hora_entrega = None
    direccion = request.POST.get('direccion', '').strip()
    observaciones = request.POST.get('observaciones', '').strip()
    menu_ids = request.POST.getlist('menu_id[]')
    cantidades = request.POST.getlist('cantidad[]')

    if not nombre or not fecha_evento or not direccion:
        messages.error(request, 'Completa todos los campos obligatorios.')
        return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)
    field_errors = _validar_limites_cotizacion(
        nombre,
        telefono,
        correo,
        direccion,
        observaciones,
    )
    if field_errors:
        return _render_vista_cotizaciones(
            request,
            cotizacion_edicion=cotizacion,
            field_errors=field_errors,
            form_data={
                **request.POST.dict(),
                'telefono': telefono,
                'correo': correo,
            },
        )
    if fecha_evento < timezone.localdate():
        messages.error(request, 'La fecha de entrega no puede ser anterior a hoy.')
        return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)
    if not hora_entrega:
        messages.error(request, 'Ingresa una hora de entrega válida.')
        return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)
    if (
        fecha_entrega_menor_a_48_horas(fecha_evento, hora_entrega)
        and request.POST.get('confirmar_poca_anticipacion') != 'si'
    ):
        messages.error(
            request,
            'La entrega es con menos de 48 horas de anticipación. Confirma que puedes preparar el pedido.',
        )
        return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)

    productos_permitidos = Menu.objects.filter(
        Q(estado_producto=True, visible_en_catalogo=True)
        | Q(pk__in=cotizacion.detalles.values('menu_id'))
    )
    cantidades_por_producto = {}
    productos_por_id = {}
    for menu_id, cantidad_str in zip(menu_ids, cantidades):
        try:
            cantidad = int(cantidad_str)
            if cantidad <= 0:
                messages.error(request, 'La cantidad debe ser mayor a cero.')
                return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)
            if cantidad > Detalle.MAX_CANTIDAD_PRODUCTO:
                messages.error(request, 'La cantidad máxima por producto es 99.')
                return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)
            producto_id = int(menu_id)
            producto = productos_permitidos.filter(id=producto_id).first()
            if producto is None:
                messages.error(request, 'Uno de los productos ya no está disponible para cotizar.')
                return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)
            productos_por_id[producto.id] = producto
            nueva_cantidad = (
                cantidades_por_producto.get(producto.id, 0) + cantidad
            )
            if nueva_cantidad > Detalle.MAX_CANTIDAD_PRODUCTO:
                messages.error(request, 'La cantidad máxima por producto es 99.')
                return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)
            cantidades_por_producto[producto.id] = nueva_cantidad
        except (ValueError, TypeError):
            continue

    items_validos = [
        (productos_por_id[producto_id], cantidad)
        for producto_id, cantidad in cantidades_por_producto.items()
    ]
    if not items_validos:
        messages.error(request, 'Agrega al menos un producto válido a la cotización.')
        return redirect('editar_cotizacion', cotizacion_id=cotizacion.id)

    cliente_actual = cotizacion.cliente
    if (
        nombre != cliente_actual.nombre
        or correo != cliente_actual.correo
        or telefono != cliente_actual.telefono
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
        for detalle in cotizacion.detalles.order_by('id')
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


def _snapshot_pedido(evento, detalles):
    return {
        'fecha_evento': evento.fecha_evento.isoformat(),
        'hora_entrega': evento.hora_entrega.strftime('%H:%M'),
        'direccion_entrega': evento.direccion_entrega,
        'observaciones': evento.observaciones,
        'productos': [
            {
                'producto': detalle.menu.nombre_producto,
                'cantidad': detalle.cantidad_raciones,
                'precio_unitario': detalle.precio_unitario_aplicado,
                'subtotal': detalle.subtotal,
            }
            for detalle in detalles
        ],
    }


def _render_modificacion_pedido(request, evento, form_values=None, items=None):
    if items is None:
        items = [
            {
                'menu_id': detalle.menu_id,
                'nombre': detalle.menu.nombre_producto,
                'cantidad': detalle.cantidad_raciones,
                'precio_unitario': detalle.precio_unitario_aplicado,
                'subtotal': detalle.subtotal,
            }
            for detalle in evento.cotizacion.detalles.select_related('menu').order_by('id')
        ]

    subtotal = sum(item['subtotal'] for item in items)
    iva = round(subtotal * 0.19) if evento.cotizacion.cliente.tipo_cliente == 'EMPRESA' else 0
    total_nuevo = subtotal + iva
    total_abonado = evento.total_abonado
    valores = {
        'fecha_evento': evento.fecha_evento.isoformat(),
        'hora_entrega': evento.hora_entrega.strftime('%H:%M'),
        'direccion': evento.direccion_entrega,
        'observaciones': evento.observaciones,
        'motivo': '',
    }
    if form_values is not None:
        for field in valores:
            valores[field] = form_values.get(field, valores[field])

    precios_historicos = {
        detalle.menu_id: detalle.precio_unitario_aplicado
        for detalle in evento.cotizacion.detalles.order_by('id')
    }
    productos = Menu.objects.filter(
        Q(estado_producto=True, visible_en_catalogo=True)
        | Q(pk__in=evento.cotizacion.detalles.values('menu_id'))
    ).distinct().order_by('nombre_producto')
    for producto in productos:
        producto.precio_para_pedido = precios_historicos.get(
            producto.id,
            producto.precio_unitario,
        )

    return render(request, 'modificar_pedido.html', {
        'evento': evento,
        'items': items,
        'productos': productos,
        'valores': valores,
        'total_abonado': total_abonado,
        'subtotal_nuevo': subtotal,
        'iva_nuevo': iva,
        'total_nuevo': total_nuevo,
        'saldo_nuevo': max(total_nuevo - total_abonado, 0),
        'excedente_nuevo': max(total_abonado - total_nuevo, 0),
        'fecha_minima': timezone.localdate(),
    })


@login_required
@user_passes_test(es_admin, login_url='agenda')
@never_cache
@transaction.atomic
def modificar_pedido_evento(request, evento_id):
    evento = get_object_or_404(
        Evento.objects.select_for_update()
        .select_related('cotizacion__cliente')
        .prefetch_related('cotizacion__detalles__menu', 'pagos'),
        id=evento_id,
    )
    cotizacion = evento.cotizacion
    if cotizacion.estado_cotizacion != 'APROBADA':
        messages.error(request, 'Solo se pueden modificar pedidos aprobados y agendados.')
        return redirect('detalle_evento', evento_id=evento.id)

    if request.method != 'POST':
        return _render_modificacion_pedido(request, evento)

    try:
        fecha_evento = parse_date(request.POST.get('fecha_evento', ''))
    except ValueError:
        fecha_evento = None
    try:
        hora_entrega = parse_time(request.POST.get('hora_entrega', ''))
    except ValueError:
        hora_entrega = None
    direccion = request.POST.get('direccion', '').strip()
    observaciones = request.POST.get('observaciones', '').strip()
    motivo = request.POST.get('motivo', '').strip()
    errores = False

    if not fecha_evento or not hora_entrega or not direccion:
        messages.error(request, 'Completa la fecha, hora y dirección de entrega.')
        errores = True
    if fecha_evento and fecha_evento < timezone.localdate():
        messages.error(request, 'La fecha de entrega no puede ser anterior a hoy.')
        errores = True
    if (
        fecha_evento
        and fecha_evento >= timezone.localdate()
        and hora_entrega
        and fecha_entrega_menor_a_48_horas(fecha_evento, hora_entrega)
        and request.POST.get('confirmar_poca_anticipacion') != 'si'
    ):
        messages.error(
            request,
            'La entrega es con menos de 48 horas de anticipación. Confirma que puedes preparar el pedido.',
        )
        errores = True
    if len(direccion) > Cotizacion.MAX_DIRECCION:
        messages.error(
            request,
            f'La dirección no puede superar los {Cotizacion.MAX_DIRECCION} caracteres.',
        )
        errores = True
    if len(observaciones) > Cotizacion.MAX_OBSERVACIONES:
        messages.error(
            request,
            f'Las observaciones logísticas no pueden superar los {Cotizacion.MAX_OBSERVACIONES} caracteres.',
        )
        errores = True
    if not motivo or len(motivo) > 500:
        messages.error(request, 'Ingresa un motivo de hasta 500 caracteres para la modificación.')
        errores = True
    if request.POST.get('confirmar_cliente') != 'si':
        messages.error(request, 'Confirma que el cliente aceptó el pedido y el nuevo total.')
        errores = True

    detalles_anteriores = list(
        cotizacion.detalles.select_related('menu').order_by('id')
    )
    precios_historicos = {
        detalle.menu_id: detalle.precio_unitario_aplicado
        for detalle in detalles_anteriores
    }
    productos_existentes = {detalle.menu_id for detalle in detalles_anteriores}
    productos_disponibles = {
        producto.id: producto
        for producto in Menu.objects.filter(
            Q(estado_producto=True, visible_en_catalogo=True)
            | Q(pk__in=productos_existentes)
        )
    }
    cantidades_por_producto = {}
    menu_ids = request.POST.getlist('menu_id[]')
    cantidades = request.POST.getlist('cantidad[]')
    if len(menu_ids) != len(cantidades):
        messages.error(request, 'Revisa las cantidades de los productos seleccionados.')
        errores = True

    for menu_id, cantidad_texto in zip(menu_ids, cantidades):
        try:
            producto_id = int(menu_id)
            cantidad = int(cantidad_texto)
        except (TypeError, ValueError):
            messages.error(request, 'Ingresa una cantidad válida para cada producto.')
            errores = True
            continue
        if cantidad <= 0:
            messages.error(request, 'La cantidad de cada producto debe ser mayor a cero.')
            errores = True
            continue
        if cantidad > Detalle.MAX_CANTIDAD_PRODUCTO:
            messages.error(request, 'La cantidad máxima por producto es 99.')
            errores = True
            continue
        producto = productos_disponibles.get(producto_id)
        if producto is None:
            messages.error(request, 'Uno de los productos ya no está disponible.')
            errores = True
            continue

        precio = precios_historicos.get(producto.id, producto.precio_unitario)
        existente = cantidades_por_producto.get(producto.id)
        if existente:
            nueva_cantidad = existente['cantidad'] + cantidad
            if nueva_cantidad > Detalle.MAX_CANTIDAD_PRODUCTO:
                messages.error(request, 'La cantidad máxima por producto es 99.')
                errores = True
                continue
            existente['cantidad'] = nueva_cantidad
        else:
            cantidades_por_producto[producto.id] = {
                'producto': producto,
                'cantidad': cantidad,
                'precio_unitario': precio,
            }

    items = [
        {
            'menu_id': item['producto'].id,
            'nombre': item['producto'].nombre_producto,
            'cantidad': item['cantidad'],
            'precio_unitario': item['precio_unitario'],
            'subtotal': item['cantidad'] * item['precio_unitario'],
        }
        for item in cantidades_por_producto.values()
    ]
    if not items:
        messages.error(request, 'Agrega al menos un producto válido al pedido.')
        errores = True

    subtotal_nuevo = sum(item['subtotal'] for item in items)
    iva_nuevo = (
        round(subtotal_nuevo * 0.19)
        if cotizacion.cliente.tipo_cliente == 'EMPRESA'
        else 0
    )
    total_nuevo = subtotal_nuevo + iva_nuevo
    excedente_nuevo = max(evento.total_abonado - total_nuevo, 0)
    if excedente_nuevo and request.POST.get('confirmar_excedente') != 'si':
        messages.error(
            request,
            'Confirma cómo se resolverá el excedente de abonos antes de guardar.',
        )
        errores = True

    if errores:
        return _render_modificacion_pedido(request, evento, request.POST, items)

    pedido_anterior = _snapshot_pedido(evento, detalles_anteriores)
    total_anterior = cotizacion.monto_total
    cotizacion.detalles.all().delete()
    for item in cantidades_por_producto.values():
        Detalle.objects.create(
            cotizacion=cotizacion,
            menu=item['producto'],
            cantidad_raciones=item['cantidad'],
            precio_unitario_aplicado=item['precio_unitario'],
            subtotal=item['cantidad'] * item['precio_unitario'],
        )

    cotizacion.fecha_evento = fecha_evento
    cotizacion.hora_entrega = hora_entrega
    cotizacion.direccion_entrega = direccion
    cotizacion.observaciones = observaciones
    cotizacion.recalcular_totales()

    evento.fecha_evento = fecha_evento
    evento.hora_entrega = hora_entrega
    evento.direccion_entrega = direccion
    evento.observaciones = observaciones
    evento.save(update_fields=[
        'fecha_evento',
        'hora_entrega',
        'direccion_entrega',
        'observaciones',
    ])

    detalles_nuevos = list(
        cotizacion.detalles.select_related('menu').order_by('id')
    )
    ModificacionCotizacion.objects.create(
        cotizacion=cotizacion,
        usuario=request.user,
        motivo=motivo,
        total_anterior=total_anterior,
        total_nuevo=cotizacion.monto_total,
        pedido_anterior=pedido_anterior,
        pedido_nuevo=_snapshot_pedido(evento, detalles_nuevos),
    )

    if excedente_nuevo:
        messages.success(
            request,
            f'Modificación guardada. Los abonos superan el nuevo total en ${excedente_nuevo:,}; coordina una devolución o acuerda dejarlo a favor.',
        )
    else:
        messages.success(request, 'Modificación guardada y registrada en el historial del evento.')
    return redirect('detalle_evento', evento_id=evento.id)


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