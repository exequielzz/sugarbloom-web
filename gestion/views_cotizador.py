from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from .models import Cliente, Menu, Cotizacion, Detalle, Evento


def es_admin(user):
    return user.is_staff or user.is_superuser


@login_required
def vista_cotizaciones(request):
    cotizaciones = Cotizacion.objects.select_related('cliente').order_by('-id')
    productos = Menu.objects.filter(estado_producto=True)
    return render(request, 'cotizaciones.html', {
        'cotizaciones': cotizaciones,
        'productos': productos,
        'puede_editar': es_admin(request.user),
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

    # Validación PF-02: campos obligatorios
    if not nombre or not contacto or not fecha_evento or not direccion:
        messages.error(request, 'Validación PF-02: Completa todos los campos obligatorios.')
        return redirect('cotizaciones')

    # Filtrar ítems válidos (> 0)
    items_validos = []
    for m_id, cant_str in zip(menu_ids, cantidades):
        try:
            cant = int(cant_str)
            if cant <= 0:
                messages.error(request, 'Validación PF-02: La cantidad debe ser mayor a cero.')
                return redirect('cotizaciones')
            producto = get_object_or_404(Menu, id=m_id)
            items_validos.append((producto, cant))
        except (ValueError, TypeError):
            continue

    if not items_validos:
        messages.error(request, 'Validación PF-02: Agrega al menos un producto válido a la cotización.')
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