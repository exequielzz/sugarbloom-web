from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse

from .models import (
    Cliente,
    Cotizacion,
    Detalle,
    Evento,
    Menu,
    ModificacionCotizacion,
    PagoAbono,
)


class CotizacionEdicionTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username='admin',
            password='test-password',
            is_staff=True,
        )
        self.client.force_login(self.admin)
        self.producto = Menu.objects.create(
            nombre_producto='Torta',
            precio_unitario=12000,
        )
        self.cliente = Cliente.objects.create(
            nombre='Cliente de prueba',
            telefono='987654321',
        )
        self.cotizacion = Cotizacion.objects.create(
            codigo='COT-2026-001',
            cliente=self.cliente,
            estado_cotizacion='PENDIENTE',
            fecha_evento='2026-12-20',
            hora_entrega='17:30',
            direccion_entrega='Calle de prueba 123',
        )
        Detalle.objects.create(
            cotizacion=self.cotizacion,
            menu=self.producto,
            cantidad_raciones=2,
            precio_unitario_aplicado=10000,
            subtotal=20000,
        )
        self.cotizacion.recalcular_totales()

    def test_pending_quote_displays_edit_option(self):
        response = self.client.get(reverse('cotizaciones'))

        self.assertContains(
            response,
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
        )
        self.assertContains(response, 'Editar')

    def test_quotation_list_searches_by_code_and_filters_status(self):
        response = self.client.get(
            reverse('cotizaciones'),
            {'q': 'COT-2026-001', 'estado': 'pendiente'},
        )

        self.assertContains(response, 'COT-2026-001')
        self.assertContains(response, 'value="COT-2026-001"')

        response = self.client.get(
            reverse('cotizaciones'),
            {'q': 'COT-2026-001', 'estado': 'aprobada'},
        )
        self.assertEqual(response.context['cotizaciones'].count(), 0)
        self.assertContains(response, 'No encontramos cotizaciones con esos filtros.')

    def test_edit_page_prefills_pending_quote(self):
        response = self.client.get(
            reverse('editar_cotizacion', args=[self.cotizacion.id])
        )

        self.assertContains(response, 'Editar Cotización COT-2026-001')
        self.assertContains(response, 'value="Cliente de prueba"')
        self.assertContains(response, 'value="2026-12-20"')
        self.assertContains(response, 'value="Calle de prueba 123"')
        self.assertContains(response, 'value="2"')
        self.assertRegex(
            response.content.decode(),
            r'id="editar-cantidad"[^>]*disabled',
        )

    def test_edit_can_approve_and_schedule_with_matching_delivery_date(self):
        response = self.client.post(
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
            {
                'accion': 'aprobar',
                'nombre': 'Cliente de prueba',
                'contacto': '987654321',
                'tipo_cliente': 'PARTICULAR',
                'fecha_evento': '2026-12-24',
                'hora_entrega': '18:00',
                'direccion': 'Nueva dirección 456',
                'observaciones': '',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['2'],
            },
        )

        self.assertRedirects(response, reverse('agenda'))
        self.cotizacion.refresh_from_db()
        evento = Evento.objects.get(cotizacion=self.cotizacion)
        self.assertEqual(self.cotizacion.estado_cotizacion, 'APROBADA')
        self.assertEqual(self.cotizacion.fecha_evento, evento.fecha_evento)
        self.assertEqual(str(evento.fecha_evento), '2026-12-24')
        self.assertEqual(evento.estado_evento, 'AGENDADO')

    def test_quotation_list_uses_event_delivery_date_for_approved_quotes(self):
        self.cotizacion.estado_cotizacion = 'APROBADA'
        self.cotizacion.fecha_evento = None
        self.cotizacion.save(update_fields=['estado_cotizacion', 'fecha_evento'])
        Evento.objects.create(
            cotizacion=self.cotizacion,
            fecha_evento='2026-12-24',
            hora_entrega='18:00',
            direccion_entrega='Dirección de prueba',
        )

        response = self.client.get(reverse('cotizaciones'))

        self.assertContains(response, 'Fecha de entrega')
        self.assertContains(response, '24 Dic 2026')

    def test_approved_quote_has_separate_agenda_and_payment_links(self):
        self.cotizacion.estado_cotizacion = 'APROBADA'
        self.cotizacion.save(update_fields=['estado_cotizacion'])
        evento = Evento.objects.create(
            cotizacion=self.cotizacion,
            fecha_evento='2026-12-24',
            hora_entrega='18:00',
            direccion_entrega='Dirección de prueba',
        )

        response = self.client.get(reverse('cotizaciones'))
        html = response.content.decode()

        self.assertIn('href="/?anio=2026&amp;mes=12"', html)
        self.assertIn(
            f'href="{reverse("detalle_evento", args=[evento.id])}"',
            html,
        )
        self.assertContains(response, 'Ver abonos')
        self.assertContains(response, 'Modificar pedido')
        self.assertContains(response, 'quote-action-full')
        self.assertContains(
            response,
            reverse('modificar_pedido_evento', args=[evento.id]),
        )
        agenda_response = self.client.get(f'{reverse("agenda")}?anio=2026&mes=12')
        self.assertContains(agenda_response, self.cliente.nombre)

    def test_edit_updates_quote_and_preserves_historical_price(self):
        response = self.client.post(
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
            {
                'nombre': 'Cliente actualizado',
                'contacto': 'cliente@example.com',
                'tipo_cliente': 'EMPRESA',
                'fecha_evento': '2026-12-20',
                'hora_entrega': '17:30',
                'direccion': 'Calle de prueba 123',
                'observaciones': 'Entregar en recepción',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['3'],
            },
        )

        self.assertRedirects(response, reverse('cotizaciones'))
        self.cotizacion.refresh_from_db()
        detalle = self.cotizacion.detalles.get()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'PENDIENTE')
        self.assertEqual(self.cotizacion.cliente.nombre, 'Cliente actualizado')
        self.assertEqual(str(self.cotizacion.fecha_evento), '2026-12-20')
        self.assertEqual(str(self.cotizacion.hora_entrega), '17:30:00')
        self.assertEqual(self.cotizacion.direccion_entrega, 'Calle de prueba 123')
        self.assertEqual(self.cotizacion.observaciones, 'Entregar en recepción')
        self.assertEqual(detalle.cantidad_raciones, 3)
        self.assertEqual(detalle.precio_unitario_aplicado, 10000)
        self.assertEqual(detalle.subtotal, 30000)
        self.assertEqual(self.cotizacion.monto_total, 35700)

    def test_create_groups_repeated_products(self):
        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': 'Cliente nuevo',
                'contacto': '987654321',
                'tipo_cliente': 'PARTICULAR',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'observaciones': '',
                'menu_id[]': [str(self.producto.id), str(self.producto.id)],
                'cantidad[]': ['2', '3'],
            },
        )

        self.assertRedirects(response, reverse('cotizaciones'))
        cotizacion = Cotizacion.objects.exclude(pk=self.cotizacion.pk).get()
        detalle = cotizacion.detalles.get()
        self.assertEqual(cotizacion.detalles.count(), 1)
        self.assertEqual(detalle.cantidad_raciones, 5)
        self.assertEqual(detalle.subtotal, 60000)

    def test_edit_groups_repeated_products_and_preserves_historical_price(self):
        response = self.client.post(
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
            {
                'nombre': 'Cliente de prueba',
                'contacto': '987654321',
                'tipo_cliente': 'PARTICULAR',
                'fecha_evento': '2026-12-20',
                'hora_entrega': '17:30',
                'direccion': 'Calle de prueba 123',
                'observaciones': '',
                'menu_id[]': [str(self.producto.id), str(self.producto.id)],
                'cantidad[]': ['2', '3'],
            },
        )

        self.assertRedirects(response, reverse('cotizaciones'))
        self.assertEqual(self.cotizacion.detalles.count(), 1)
        detalle = self.cotizacion.detalles.get()
        self.assertEqual(detalle.cantidad_raciones, 5)
        self.assertEqual(detalle.precio_unitario_aplicado, 10000)
        self.assertEqual(detalle.subtotal, 50000)

    def test_edit_without_products_returns_an_error_instead_of_saving(self):
        response = self.client.post(
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
            {
                'nombre': 'Cliente de prueba',
                'contacto': '987654321',
                'tipo_cliente': 'PARTICULAR',
                'fecha_evento': '2026-12-20',
                'hora_entrega': '17:30',
                'direccion': 'Calle de prueba 123',
                'observaciones': '',
            },
            follow=True,
        )

        self.assertContains(response, 'Agrega al menos un producto válido a la cotización.')
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'PENDIENTE')
        self.assertEqual(self.cotizacion.detalles.count(), 1)

    def test_reopening_approved_quote_redirects_to_its_event(self):
        self.cotizacion.estado_cotizacion = 'APROBADA'
        self.cotizacion.save(update_fields=['estado_cotizacion'])
        evento = Evento.objects.create(
            cotizacion=self.cotizacion,
            fecha_evento=self.cotizacion.fecha_evento,
            hora_entrega=self.cotizacion.hora_entrega,
            direccion_entrega=self.cotizacion.direccion_entrega,
        )

        response = self.client.get(
            reverse('editar_cotizacion', args=[self.cotizacion.id])
        )

        self.assertRedirects(
            response,
            reverse('detalle_evento', args=[evento.id]),
        )

    def test_stale_approval_post_does_not_create_duplicate_event(self):
        self.cotizacion.estado_cotizacion = 'APROBADA'
        self.cotizacion.save(update_fields=['estado_cotizacion'])
        evento = Evento.objects.create(
            cotizacion=self.cotizacion,
            fecha_evento=self.cotizacion.fecha_evento,
            hora_entrega=self.cotizacion.hora_entrega,
            direccion_entrega=self.cotizacion.direccion_entrega,
        )

        response = self.client.post(
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
            {'accion': 'aprobar'},
            follow=True,
        )

        self.assertContains(response, 'ya fue aprobada y agendada.')
        self.assertEqual(
            response.redirect_chain[-1][0],
            reverse('detalle_evento', args=[evento.id]),
        )
        self.assertEqual(Evento.objects.filter(cotizacion=self.cotizacion).count(), 1)


class CotizacionCierreTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username='admin-cierre',
            password='test-password',
            is_staff=True,
        )
        self.client.force_login(self.admin)
        self.cliente = Cliente.objects.create(nombre='Cliente cierre')
        self.cotizacion = Cotizacion.objects.create(
            codigo='COT-2026-099',
            cliente=self.cliente,
            estado_cotizacion='PENDIENTE',
            fecha_evento='2026-12-20',
            hora_entrega='17:30',
            direccion_entrega='Calle de prueba 123',
        )

    def test_cancelled_status_has_red_inline_pill_styles(self):
        self.cotizacion.estado_cotizacion = 'CANCELADA'
        self.cotizacion.save(update_fields=['estado_cotizacion'])

        response = self.client.get(reverse('cotizaciones'))

        self.assertContains(
            response,
            'style="background-color:#FCE8E6; color:#C5221F;"',
        )

    def test_pending_quote_can_be_rejected_with_reason_and_audit(self):
        response = self.client.post(
            reverse('cerrar_cotizacion', args=[self.cotizacion.id]),
            {'accion': 'RECHAZAR', 'motivo': 'No tenemos disponibilidad'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('cotizaciones')))
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'RECHAZADA')
        self.assertEqual(self.cotizacion.motivo_cierre, 'No tenemos disponibilidad')
        self.assertEqual(self.cotizacion.usuario_cierre, self.admin)
        self.assertIsNotNone(self.cotizacion.fecha_cierre)

    def test_approved_quote_can_be_cancelled_without_deleting_payments(self):
        self.cotizacion.estado_cotizacion = 'APROBADA'
        self.cotizacion.save(update_fields=['estado_cotizacion'])
        evento = Evento.objects.create(
            cotizacion=self.cotizacion,
            fecha_evento='2026-12-20',
            hora_entrega='17:30',
            direccion_entrega='Calle de prueba 123',
        )
        pago = PagoAbono.objects.create(
            evento=evento,
            fecha_pago='2026-12-16',
            monto_abonado=10000,
        )
        url = reverse('cerrar_cotizacion', args=[self.cotizacion.id])
        datos = {
            'accion': 'CANCELAR',
            'motivo': 'El cliente suspendió el evento',
            'resolucion_abonos': 'Coordinar devolución con el cliente',
        }

        response = self.client.post(url, datos, follow=True)
        self.assertContains(response, 'Confirma que revisarás la resolución')
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'APROBADA')

        datos['confirmar_abonos'] = 'si'
        datos.pop('resolucion_abonos')
        response = self.client.post(url, datos, follow=True)
        self.assertContains(response, 'Ingresa el plan de resolución')
        self.cotizacion.refresh_from_db()
        evento.refresh_from_db()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'APROBADA')
        self.assertEqual(evento.estado_evento, 'AGENDADO')

        datos['resolucion_abonos'] = 'Coordinar devolución con el cliente'
        response = self.client.post(url, datos)
        self.assertRedirects(response, reverse('cotizaciones'))
        self.cotizacion.refresh_from_db()
        evento.refresh_from_db()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'CANCELADA')
        self.assertEqual(self.cotizacion.motivo_cierre, 'El cliente suspendió el evento')
        self.assertEqual(
            self.cotizacion.resolucion_abonos,
            'Coordinar devolución con el cliente',
        )
        self.assertEqual(evento.estado_evento, 'CANCELADO')
        self.assertTrue(PagoAbono.objects.filter(pk=pago.pk).exists())
        self.assertEqual(Evento.objects.filter(fecha_evento='2026-12-20').count(), 1)

        agenda_response = self.client.get('/?anio=2026&mes=12')
        self.assertNotContains(agenda_response, 'Cliente cierre')
        abono_response = self.client.post(
            reverse('registrar_abono', args=[evento.id]),
            {'monto_abonado': '1000'},
            follow=True,
        )
        self.assertContains(abono_response, 'No se pueden registrar abonos')
        self.assertEqual(PagoAbono.objects.filter(evento=evento).count(), 1)

    def test_rejection_requires_pending_state(self):
        self.cotizacion.estado_cotizacion = 'APROBADA'
        self.cotizacion.save(update_fields=['estado_cotizacion'])

        response = self.client.post(
            reverse('cerrar_cotizacion', args=[self.cotizacion.id]),
            {'accion': 'RECHAZAR', 'motivo': 'Motivo'},
            follow=True,
        )

        self.assertContains(response, 'Solo se pueden rechazar cotizaciones pendientes.')
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'APROBADA')
        self.assertIsNone(self.cotizacion.fecha_cierre)

    def test_only_admin_can_close_quotes(self):
        viewer = get_user_model().objects.create_user(
            username='viewer-cierre',
            password='test-password',
        )
        self.client.force_login(viewer)

        response = self.client.post(
            reverse('cerrar_cotizacion', args=[self.cotizacion.id]),
            {'accion': 'RECHAZAR', 'motivo': 'No tenemos disponibilidad'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('cotizaciones')))
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'PENDIENTE')
        self.assertIsNone(self.cotizacion.fecha_cierre)


class PedidoAprobadoModificacionTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username='admin-modificacion',
            password='test-password',
            is_staff=True,
        )
        self.client.force_login(self.admin)
        self.cliente = Cliente.objects.create(
            nombre='Cliente con evento',
            telefono='987654321',
            tipo_cliente='EMPRESA',
        )
        self.producto = Menu.objects.create(
            nombre_producto='Torta',
            precio_unitario=14000,
        )
        self.producto_nuevo = Menu.objects.create(
            nombre_producto='Jugos',
            precio_unitario=5000,
        )
        self.cotizacion = Cotizacion.objects.create(
            codigo='COT-2026-050',
            cliente=self.cliente,
            estado_cotizacion='APROBADA',
            fecha_evento='2026-12-20',
            hora_entrega='17:30',
            direccion_entrega='Calle Original 123',
            observaciones='Montaje inicial',
        )
        Detalle.objects.create(
            cotizacion=self.cotizacion,
            menu=self.producto,
            cantidad_raciones=2,
            precio_unitario_aplicado=10000,
            subtotal=20000,
        )
        self.cotizacion.recalcular_totales()
        self.evento = Evento.objects.create(
            cotizacion=self.cotizacion,
            fecha_evento='2026-12-20',
            hora_entrega='17:30',
            direccion_entrega='Calle Original 123',
            observaciones='Montaje inicial',
        )

    def _datos_modificacion(self, menu_ids, cantidades, **overrides):
        datos = {
            'fecha_evento': '2026-12-21',
            'hora_entrega': '18:00',
            'direccion': 'Calle Actualizada 456',
            'observaciones': 'Entrega en el salón',
            'motivo': 'El cliente solicitó más productos',
            'confirmar_cliente': 'si',
            'menu_id[]': menu_ids,
            'cantidad[]': cantidades,
        }
        datos.update(overrides)
        return datos

    def test_event_detail_links_to_modification_form(self):
        response = self.client.get(
            reverse('detalle_evento', args=[self.evento.id])
        )

        self.assertContains(response, 'Modificar pedido')
        self.assertContains(
            response,
            reverse('modificar_pedido_evento', args=[self.evento.id]),
        )

    def test_modification_form_shows_historical_price_for_existing_products(self):
        response = self.client.get(
            reverse('modificar_pedido_evento', args=[self.evento.id])
        )

        self.assertContains(
            response,
            f'data-precio="{self.cotizacion.detalles.get().precio_unitario_aplicado}"',
        )

    def test_approved_order_modification_updates_event_and_records_history(self):
        PagoAbono.objects.create(
            evento=self.evento,
            fecha_pago='2026-12-16',
            monto_abonado=5000,
        )
        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            self._datos_modificacion(
                [str(self.producto.id), str(self.producto_nuevo.id)],
                ['3', '1'],
            ),
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse('detalle_evento', args=[self.evento.id]),
        )
        self.assertContains(response, 'Historial de modificaciones')
        self.assertContains(response, 'El cliente solicitó más productos')
        self.cotizacion.refresh_from_db()
        self.evento.refresh_from_db()
        self.assertEqual(self.cotizacion.estado_cotizacion, 'APROBADA')
        self.assertEqual(self.cotizacion.fecha_evento, self.evento.fecha_evento)
        self.assertEqual(str(self.evento.fecha_evento), '2026-12-21')
        self.assertEqual(str(self.evento.hora_entrega), '18:00:00')
        self.assertEqual(self.evento.direccion_entrega, 'Calle Actualizada 456')
        self.assertEqual(self.evento.observaciones, 'Entrega en el salón')
        self.assertEqual(self.cotizacion.monto_total, 41650)
        self.assertEqual(self.evento.total_abonado, 5000)
        self.assertEqual(self.evento.saldo_pendiente, 36650)
        self.assertEqual(
            self.cotizacion.detalles.get(menu=self.producto).precio_unitario_aplicado,
            10000,
        )
        self.assertEqual(
            self.cotizacion.detalles.get(menu=self.producto_nuevo).precio_unitario_aplicado,
            5000,
        )

        modificacion = ModificacionCotizacion.objects.get(cotizacion=self.cotizacion)
        self.assertEqual(modificacion.usuario, self.admin)
        self.assertEqual(modificacion.motivo, 'El cliente solicitó más productos')
        self.assertEqual(modificacion.total_anterior, 23800)
        self.assertEqual(modificacion.total_nuevo, 41650)
        self.assertEqual(modificacion.pedido_anterior['productos'][0]['cantidad'], 2)
        self.assertEqual(modificacion.pedido_nuevo['productos'][0]['cantidad'], 3)

    def test_overpayment_requires_acknowledgement_and_does_not_change_payments(self):
        PagoAbono.objects.create(
            evento=self.evento,
            fecha_pago='2026-12-16',
            monto_abonado=30000,
        )
        datos = self._datos_modificacion([str(self.producto.id)], ['1'])
        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            datos,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Confirma cómo se resolverá el excedente')
        self.assertEqual(ModificacionCotizacion.objects.count(), 0)
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.monto_total, 23800)
        self.assertEqual(self.cotizacion.detalles.get().cantidad_raciones, 2)

        datos['confirmar_excedente'] = 'si'
        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            datos,
            follow=True,
        )

        self.assertContains(response, 'Los abonos superan el total actualizado')
        self.cotizacion.refresh_from_db()
        self.evento.refresh_from_db()
        self.assertEqual(self.cotizacion.monto_total, 11900)
        self.assertEqual(self.evento.total_abonado, 30000)
        self.assertEqual(self.evento.excedente_abonos, 18100)
        self.assertEqual(ModificacionCotizacion.objects.count(), 1)

    def test_modification_requires_customer_confirmation_and_reason(self):
        datos = self._datos_modificacion(
            [str(self.producto.id)],
            ['3'],
            confirmar_cliente='',
            motivo='',
        )
        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            datos,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'el cliente aceptó el pedido y el nuevo total')
        self.assertContains(response, 'Ingresa un motivo')
        self.assertEqual(ModificacionCotizacion.objects.count(), 0)
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.monto_total, 23800)

    def test_pending_quote_cannot_use_approved_order_modification(self):
        self.cotizacion.estado_cotizacion = 'PENDIENTE'
        self.cotizacion.save(update_fields=['estado_cotizacion'])

        response = self.client.get(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            follow=True,
        )

        self.assertContains(
            response,
            'Solo se pueden modificar pedidos aprobados y agendados.',
        )
        self.assertEqual(ModificacionCotizacion.objects.count(), 0)

    def test_only_admin_can_open_approved_order_modification(self):
        viewer = get_user_model().objects.create_user(
            username='viewer-modificacion',
            password='test-password',
        )
        self.client.force_login(viewer)

        response = self.client.get(
            reverse('modificar_pedido_evento', args=[self.evento.id])
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('agenda')))
        self.assertEqual(ModificacionCotizacion.objects.count(), 0)

# Create your tests here.
