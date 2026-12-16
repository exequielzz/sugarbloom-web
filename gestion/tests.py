from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse

from .models import Cliente, Cotizacion, Detalle, Evento, Menu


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

# Create your tests here.
