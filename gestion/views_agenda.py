import calendar
from datetime import date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib import messages
from django.utils.formats import date_format
from django.utils import timezone
from .models import Cotizacion, Evento, PagoAbono


def es_admin(user):
    return user.is_staff or user.is_superuser


@login_required
def vista_agenda(request):
    hoy = timezone.localdate()
    anio = int(request.GET.get('anio', hoy.year))
    mes = int(request.GET.get('mes', hoy.month))

    eventos_mes = Evento.objects.select_related('cotizacion__cliente').filter(
        fecha_evento__year=anio,
        fecha_evento__month=mes,
    ).exclude(estado_evento='CANCELADO').order_by('fecha_evento', 'hora_entrega')

    # Contadores KPI superiores
    total_eventos = eventos_mes.count()
    abonos_pagados = sum(1 for e in eventos_mes if e.total_abonado > 0)
    pagos_pendientes = sum(1 for e in eventos_mes if e.saldo_pendiente > 0)

    # Agrupar eventos por día para detectar topes de fecha
    eventos_por_dia = {}
    for ev in eventos_mes:
        dia = ev.fecha_evento.day
        eventos_por_dia.setdefault(dia, []).append(ev)

    cal = calendar.Calendar(firstweekday=0)  # Lunes primero
    semanas = []
    for semana in cal.monthdayscalendar(anio, mes):
        fila = []
        for dia in semana:
            evs = eventos_por_dia.get(dia, []) if dia != 0 else []
            fila.append({
                'dia': dia,
                'eventos': evs,
                'tiene_tope': len(evs) > 1,
            })
        semanas.append(fila)

    return render(request, 'agenda.html', {
        'anio': anio,
        'mes': mes,
        'nombre_mes': date_format(date(anio, mes, 1), 'F Y').capitalize(),
        'semanas': semanas,
        'total_eventos': total_eventos,
        'abonos_pagados': abonos_pagados,
        'pagos_pendientes': pagos_pendientes,
        'puede_editar': es_admin(request.user),
    })


@login_required
def detalle_evento(request, evento_id):
    evento = get_object_or_404(
        Evento.objects.select_related('cotizacion__cliente').prefetch_related(
            'cotizacion__detalles__menu',
            'cotizacion__modificaciones__usuario',
            'pagos',
        ),
        id=evento_id
    )
    return render(request, 'detalle_evento.html', {
        'evento': evento,
        'puede_editar': es_admin(request.user),
    })


@login_required
@user_passes_test(es_admin, login_url='agenda')
def registrar_abono(request, evento_id):
    evento = get_object_or_404(Evento, id=evento_id)
    if evento.estado_evento == 'CANCELADO':
        messages.error(request, 'No se pueden registrar abonos para un evento cancelado.')
        return redirect('detalle_evento', evento_id=evento.id)
    if request.method == 'POST':
        try:
            monto = int(request.POST.get('monto_abonado', 0))
            metodo = request.POST.get('metodo_pago', 'TRANSFERENCIA')
            fecha_pago = request.POST.get('fecha_pago') or timezone.localdate()

            # Validación de borde
            if monto <= 0:
                messages.error(request, 'El abono debe ser mayor a $0.')
                return redirect('detalle_evento', evento_id=evento.id)

            if monto > evento.saldo_pendiente:
                messages.error(
                    request,
                    f'El abono (${monto:,}) excede el saldo pendiente real (${evento.saldo_pendiente:,}).'
                )
                return redirect('detalle_evento', evento_id=evento.id)

            PagoAbono.objects.create(
                evento=evento,
                fecha_pago=fecha_pago,
                monto_abonado=monto,
                metodo_pago=metodo,
            )
            messages.success(
                request,
                f'Abono de ${monto:,} registrado. Nuevo saldo pendiente: ${evento.saldo_pendiente:,}.'
            )
        except ValueError:
            messages.error(request, 'Ingresa un monto válido.')

    return redirect('detalle_evento', evento_id=evento.id)