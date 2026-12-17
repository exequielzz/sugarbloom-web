import re
from datetime import timedelta
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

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
            reverse('detalle_cotizacion', args=[self.cotizacion.id]),
        )
        self.assertContains(response, 'class="quote-row-selectable"')
        self.assertContains(response, 'tabindex="0"')
        self.assertNotContains(
            response,
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
        )
        self.assertNotContains(response, 'Rechazar')

        detail_response = self.client.get(
            reverse('detalle_cotizacion', args=[self.cotizacion.id])
        )
        self.assertContains(detail_response, 'Editar cotización')
        self.assertContains(detail_response, 'Rechazar')

    def test_quote_detail_displays_products_totals_and_whatsapp_action(self):
        response = self.client.get(
            reverse('detalle_cotizacion', args=[self.cotizacion.id])
        )

        self.assertContains(response, 'COT-2026-001')
        self.assertContains(response, 'Cliente de prueba')
        self.assertContains(response, 'Torta')
        self.assertContains(response, '$20.000')
        self.assertContains(response, 'Copiar detalle para WhatsApp')
        self.assertEqual(
            response.context['whatsapp_datos']['productos'][0]['nombre'],
            'Torta',
        )

    def test_closed_quote_detail_shows_reason_without_whatsapp_action(self):
        self.cotizacion.estado_cotizacion = 'RECHAZADA'
        self.cotizacion.motivo_cierre = 'El cliente desistió'
        self.cotizacion.fecha_cierre = timezone.now()
        self.cotizacion.usuario_cierre = self.admin
        self.cotizacion.save(
            update_fields=[
                'estado_cotizacion',
                'motivo_cierre',
                'fecha_cierre',
                'usuario_cierre',
            ]
        )

        response = self.client.get(
            reverse('detalle_cotizacion', args=[self.cotizacion.id])
        )

        self.assertContains(response, 'El cliente desistió')
        self.assertNotContains(response, 'Copiar detalle para WhatsApp')
        self.assertNotContains(response, 'Rechazar')
        self.assertNotContains(response, 'Cancelar evento')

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

    def test_agenda_displays_month_name_in_spanish(self):
        response = self.client.get(
            reverse('agenda'),
            {'anio': '2026', 'mes': '1'},
        )

        self.assertContains(response, 'Agenda digital — Enero 2026')

    def test_edit_page_prefills_pending_quote(self):
        response = self.client.get(
            reverse('editar_cotizacion', args=[self.cotizacion.id])
        )
        html = response.content.decode()

        self.assertContains(response, 'Editar Cotización COT-2026-001')
        self.assertContains(
            response,
            f'min="{timezone.localdate().isoformat()}"',
        )
        self.assertContains(response, 'value="Cliente de prueba"')
        self.assertContains(response, 'value="2026-12-20"')
        self.assertContains(response, 'value="Calle de prueba 123"')
        self.assertNotContains(response, 'Aviso: el teléfono no puede superar los 20 caracteres.')
        self.assertContains(response, 'value="2"')
        self.assertIn('name="nombre" id="cli-nombre" maxlength="100"', html)
        self.assertIn('name="telefono" id="cli-telefono" maxlength="20"', html)
        self.assertIn('name="correo" id="cli-correo" maxlength="100"', html)
        self.assertIn('name="direccion" maxlength="150"', html)
        self.assertIn('name="observaciones" maxlength="300"', html)
        self.assertRegex(
            html,
            r'<input type="email" name="correo" id="cli-correo" maxlength="100"[^>]*>',
        )
        self.assertNotIn(
            'required',
            re.search(
                r'<input type="email" name="correo" id="cli-correo" maxlength="100"[^>]*>',
                html,
            ).group(0),
        )
        self.assertRegex(
            html,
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

        self.assertNotIn('href="/?anio=2026&amp;mes=12"', html)
        self.assertNotIn(
            f'href="{reverse("detalle_evento", args=[evento.id])}"',
            html,
        )
        self.assertNotContains(response, 'Ver abonos')
        self.assertNotContains(response, 'Modificar pedido')
        self.assertContains(
            response,
            reverse('detalle_cotizacion', args=[self.cotizacion.id]),
        )

    def test_approved_quote_detail_shows_payments_and_balance(self):
        self.cotizacion.estado_cotizacion = 'APROBADA'
        self.cotizacion.save(update_fields=['estado_cotizacion'])
        evento = Evento.objects.create(
            cotizacion=self.cotizacion,
            fecha_evento='2026-12-24',
            hora_entrega='18:00',
            direccion_entrega='Dirección de prueba',
        )
        PagoAbono.objects.create(
            evento=evento,
            fecha_pago='2026-12-01',
            monto_abonado=5000,
            metodo_pago='EFECTIVO',
        )

        response = self.client.get(
            reverse('detalle_cotizacion', args=[self.cotizacion.id])
        )

        self.assertContains(response, 'Abonos y saldo')
        self.assertContains(response, 'Efectivo')
        self.assertContains(response, '$5.000')
        self.assertContains(response, '$15.000')
        self.assertContains(response, 'Copiar detalle para WhatsApp')
        self.assertContains(
            response,
            reverse('modificar_pedido_evento', args=[evento.id]),
        )
        self.assertContains(response, reverse('detalle_evento', args=[evento.id]))
        self.assertContains(response, 'Cancelar evento')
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

    def test_create_rejects_phone_over_20_characters(self):
        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': 'Cliente nuevo',
                'contacto': '123456789012345678901',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['2'],
            },
        )

        self.assertContains(response, 'El WhatsApp no puede superar los 20 caracteres.')
        self.assertContains(response, 'aria-invalid="true"')
        self.assertNotContains(response, 'Aviso: el teléfono no puede superar los 20 caracteres.')
        self.assertContains(response, 'document.querySelector')
        self.assertEqual(
            response.context['form_data']['telefono'],
            '123456789012345678901',
        )
        self.assertEqual(Cotizacion.objects.count(), 1)

    def test_edit_rejects_phone_over_20_characters(self):
        response = self.client.post(
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
            {
                'nombre': 'Cliente de prueba',
                'contacto': '123456789012345678901',
                'fecha_evento': '2026-12-20',
                'hora_entrega': '17:30',
                'direccion': 'Calle de prueba 123',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['3'],
            },
        )

        self.assertContains(response, 'El WhatsApp no puede superar los 20 caracteres.')
        self.assertContains(response, 'aria-invalid="true"')
        self.assertNotContains(response, 'Aviso: el teléfono no puede superar los 20 caracteres.')
        self.assertEqual(
            response.context['form_data']['telefono'],
            '123456789012345678901',
        )
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.cliente.telefono, '987654321')
        self.assertEqual(self.cotizacion.detalles.get().cantidad_raciones, 2)

    def test_create_accepts_optional_email_without_whatsapp(self):
        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': 'Cliente con correo',
                'telefono': '',
                'correo': 'cliente@example.com',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['2'],
            },
        )

        self.assertRedirects(response, reverse('cotizaciones'))
        cliente = Cliente.objects.get(nombre='Cliente con correo')
        self.assertEqual(cliente.correo, 'cliente@example.com')
        self.assertEqual(cliente.telefono, '')

    def test_create_updates_contact_details_for_an_existing_client(self):
        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': self.cliente.nombre,
                'telefono': '123456789',
                'correo': 'actualizado@example.com',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['2'],
            },
        )

        self.assertRedirects(response, reverse('cotizaciones'))
        self.cliente.refresh_from_db()
        self.assertEqual(self.cliente.telefono, '123456789')
        self.assertEqual(self.cliente.correo, 'actualizado@example.com')

    def test_create_rejects_text_fields_above_their_limits(self):
        casos = [
            ('nombre', 'N' * 101, 'nombre'),
            ('correo', 'c' * 101, 'correo'),
            ('direccion', 'D' * 151, 'direccion'),
            ('observaciones', 'O' * 301, 'observaciones'),
        ]
        for campo, valor, error_campo in casos:
            with self.subTest(campo=campo):
                datos = {
                    'nombre': 'Cliente nuevo',
                    'telefono': '987654321',
                    'correo': '',
                    'fecha_evento': '2026-12-25',
                    'hora_entrega': '17:30',
                    'direccion': 'Calle Nueva 456',
                    'observaciones': '',
                    'menu_id[]': [str(self.producto.id)],
                    'cantidad[]': ['2'],
                }
                datos[campo] = valor
                response = self.client.post(reverse('crear_cotizacion'), datos)

                self.assertIn(error_campo, response.context['field_errors'])
                self.assertEqual(Cotizacion.objects.count(), 1)

    def test_create_rejects_delivery_before_today(self):
        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': 'Cliente nuevo',
                'contacto': '987654321',
                'fecha_evento': (timezone.localdate() - timedelta(days=1)).isoformat(),
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['2'],
            },
            follow=True,
        )

        self.assertContains(response, 'La fecha de entrega no puede ser anterior a hoy.')
        self.assertEqual(Cotizacion.objects.count(), 1)

    def test_create_warns_and_requires_confirmation_under_48_hours(self):
        fecha_entrega = timezone.localtime(timezone.now()) + timedelta(hours=24)
        datos = {
            'nombre': 'Cliente nuevo',
            'contacto': '987654321',
            'fecha_evento': fecha_entrega.date().isoformat(),
            'hora_entrega': fecha_entrega.strftime('%H:%M'),
            'direccion': 'Calle Nueva 456',
            'menu_id[]': [str(self.producto.id)],
            'cantidad[]': ['2'],
        }

        response = self.client.post(
            reverse('crear_cotizacion'),
            datos,
            follow=True,
        )
        self.assertContains(
            response,
            'La entrega es con menos de 48 horas de anticipación.',
        )
        self.assertEqual(Cotizacion.objects.count(), 1)

        datos['confirmar_poca_anticipacion'] = 'si'
        response = self.client.post(reverse('crear_cotizacion'), datos)

        self.assertRedirects(response, reverse('cotizaciones'))
        self.assertEqual(Cotizacion.objects.count(), 2)

    def test_create_rejects_quantity_above_99(self):
        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': 'Cliente nuevo',
                'contacto': '987654321',
                'tipo_cliente': 'PARTICULAR',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['100'],
            },
            follow=True,
        )

        self.assertContains(response, 'La cantidad máxima por producto es 99.')
        self.assertEqual(Cotizacion.objects.count(), 1)

    def test_create_rejects_duplicate_rows_over_99(self):
        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': 'Cliente nuevo',
                'contacto': '987654321',
                'tipo_cliente': 'PARTICULAR',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'menu_id[]': [str(self.producto.id), str(self.producto.id)],
                'cantidad[]': ['50', '50'],
            },
            follow=True,
        )

        self.assertContains(response, 'La cantidad máxima por producto es 99.')
        self.assertEqual(Cotizacion.objects.count(), 1)

    def test_create_accepts_quantity_99(self):
        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': 'Cliente nuevo',
                'contacto': '987654321',
                'tipo_cliente': 'PARTICULAR',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['99'],
            },
        )

        self.assertRedirects(response, reverse('cotizaciones'))
        cotizacion = Cotizacion.objects.exclude(pk=self.cotizacion.pk).get()
        self.assertEqual(
            cotizacion.detalles.get(menu=self.producto).cantidad_raciones,
            99,
        )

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

    def test_edit_rejects_quantity_above_99(self):
        response = self.client.post(
            reverse('editar_cotizacion', args=[self.cotizacion.id]),
            {
                'nombre': 'Cliente de prueba',
                'contacto': '987654321',
                'tipo_cliente': 'PARTICULAR',
                'fecha_evento': '2026-12-20',
                'hora_entrega': '17:30',
                'direccion': 'Calle de prueba 123',
                'menu_id[]': [str(self.producto.id)],
                'cantidad[]': ['100'],
            },
            follow=True,
        )

        self.assertContains(response, 'La cantidad máxima por producto es 99.')
        self.assertEqual(self.cotizacion.detalles.get().cantidad_raciones, 2)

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


class MenuPrecioMaximoTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username='admin-precio-maximo',
            password='test-password',
            is_staff=True,
        )
        self.client.force_login(self.admin)

    def _datos_producto(self, nombre, precio):
        return {
            'nombre_producto': nombre,
            'categoria': 'Banquetería',
            'descripcion': '',
            'precio_unitario': str(precio),
        }

    def test_creation_rejects_prices_above_one_million(self):
        response = self.client.post(
            reverse('crear_producto'),
            self._datos_producto('Producto caro', 1_000_001),
        )

        self.assertContains(response, 'El precio no puede superar $1.000.000 CLP.')
        self.assertFalse(Menu.objects.filter(nombre_producto='Producto caro').exists())

    def test_creation_accepts_exactly_one_million(self):
        response = self.client.post(
            reverse('crear_producto'),
            self._datos_producto('Producto al límite', 1_000_000),
        )

        self.assertRedirects(response, reverse('catalogo'))
        self.assertEqual(
            Menu.objects.get(nombre_producto='Producto al límite').precio_unitario,
            1_000_000,
        )

    def test_existing_price_above_limit_can_stay_but_not_increase(self):
        producto = Menu.objects.create(
            nombre_producto='Producto antiguo',
            precio_unitario=1_200_000,
        )

        response = self.client.get(
            reverse('editar_producto', args=[producto.id])
        )
        self.assertContains(response, 'max="1200000"')

        response = self.client.post(
            reverse('editar_producto', args=[producto.id]),
            self._datos_producto(producto.nombre_producto, 1_200_000),
        )
        self.assertRedirects(response, reverse('catalogo'))

        response = self.client.post(
            reverse('editar_producto', args=[producto.id]),
            self._datos_producto(producto.nombre_producto, 1_200_001),
        )
        self.assertContains(response, 'El precio no puede superar $1.000.000 CLP.')
        producto.refresh_from_db()
        self.assertEqual(producto.precio_unitario, 1_200_000)


class MenuDisponibilidadTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username='admin-disponibilidad',
            password='test-password',
            is_staff=True,
        )
        self.client.force_login(self.admin)
        self.producto_disponible = Menu.objects.create(
            nombre_producto='Producto disponible',
            precio_unitario=10000,
        )
        self.producto_no_disponible = Menu.objects.create(
            nombre_producto='Producto no disponible',
            precio_unitario=12000,
            estado_producto=False,
        )

    def test_catalog_filters_unavailable_products_and_shows_toggle_actions(self):
        response = self.client.get(reverse('catalogo'))

        self.assertContains(response, self.producto_disponible.nombre_producto)
        self.assertNotContains(response, self.producto_no_disponible.nombre_producto)

        response = self.client.get(
            reverse('catalogo'),
            {'estado': 'no_disponibles'},
        )
        self.assertContains(response, self.producto_no_disponible.nombre_producto)
        self.assertContains(response, 'Marcar disponible')

    def test_availability_toggle_updates_product_and_catalog_filter(self):
        response = self.client.post(
            reverse('cambiar_estado_producto', args=[self.producto_disponible.id]),
            {'estado': 'disponibles'},
            follow=True,
        )

        self.producto_disponible.refresh_from_db()
        self.assertFalse(self.producto_disponible.estado_producto)
        self.assertIn('estado=no_disponibles', response.redirect_chain[0][0])
        self.assertContains(response, 'ya no está disponible para nuevas cotizaciones.')

        response = self.client.post(
            reverse('cambiar_estado_producto', args=[self.producto_disponible.id]),
            {'estado': 'no_disponibles'},
            follow=True,
        )
        self.producto_disponible.refresh_from_db()
        self.assertTrue(self.producto_disponible.estado_producto)
        self.assertIn('estado=disponibles', response.redirect_chain[0][0])
        self.assertContains(response, 'ahora está disponible para nuevas cotizaciones.')

    def test_unavailable_product_cannot_be_added_to_a_new_quote(self):
        response = self.client.get(reverse('cotizaciones'))
        self.assertNotContains(response, self.producto_no_disponible.nombre_producto)

        response = self.client.post(
            reverse('crear_cotizacion'),
            {
                'nombre': 'Cliente nuevo',
                'telefono': '987654321',
                'correo': '',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'observaciones': '',
                'menu_id[]': [str(self.producto_no_disponible.id)],
                'cantidad[]': ['2'],
            },
            follow=True,
        )

        self.assertContains(response, 'Uno de los productos ya no está disponible para cotizar.')
        self.assertEqual(Cotizacion.objects.count(), 0)

    def test_existing_unavailable_quote_item_remains_editable_but_other_unavailable_items_do_not(self):
        producto_no_disponible_nuevo = Menu.objects.create(
            nombre_producto='Otro producto no disponible',
            precio_unitario=9000,
            estado_producto=False,
        )
        cliente = Cliente.objects.create(
            nombre='Cliente con producto no disponible',
            telefono='987654321',
        )
        cotizacion = Cotizacion.objects.create(
            codigo='COT-2026-150',
            cliente=cliente,
            estado_cotizacion='PENDIENTE',
            fecha_evento='2026-12-25',
            hora_entrega='17:30',
            direccion_entrega='Calle Nueva 456',
        )
        Detalle.objects.create(
            cotizacion=cotizacion,
            menu=self.producto_no_disponible,
            cantidad_raciones=2,
            precio_unitario_aplicado=12000,
            subtotal=24000,
        )

        response = self.client.get(
            reverse('editar_cotizacion', args=[cotizacion.id])
        )
        self.assertContains(response, self.producto_no_disponible.nombre_producto)
        self.assertContains(response, self.producto_disponible.nombre_producto)
        self.assertNotContains(response, producto_no_disponible_nuevo.nombre_producto)

        response = self.client.post(
            reverse('editar_cotizacion', args=[cotizacion.id]),
            {
                'nombre': cliente.nombre,
                'telefono': cliente.telefono,
                'correo': '',
                'fecha_evento': '2026-12-25',
                'hora_entrega': '17:30',
                'direccion': 'Calle Nueva 456',
                'observaciones': '',
                'menu_id[]': [str(producto_no_disponible_nuevo.id)],
                'cantidad[]': ['1'],
            },
            follow=True,
        )

        self.assertContains(response, 'Uno de los productos ya no está disponible para cotizar.')
        cotizacion.refresh_from_db()
        self.assertEqual(
            cotizacion.detalles.get().menu_id,
            self.producto_no_disponible.id,
        )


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
        self.assertEqual(
            response.url,
            reverse('detalle_cotizacion', args=[self.cotizacion.id]),
        )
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
        self.assertRedirects(
            response,
            reverse('detalle_cotizacion', args=[self.cotizacion.id]),
        )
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

        self.assertContains(response, 'name="direccion" maxlength="150"')
        self.assertContains(response, 'name="observaciones" maxlength="300"')
        self.assertContains(
            response,
            f'data-precio="{self.cotizacion.detalles.get().precio_unitario_aplicado}"',
        )

    def test_approved_order_rejects_address_and_observations_over_limits(self):
        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            self._datos_modificacion(
                [str(self.producto.id)],
                ['3'],
                direccion='D' * 151,
                observaciones='O' * 301,
            ),
            follow=True,
        )

        self.assertContains(response, 'La dirección no puede superar los 150 caracteres.')
        self.assertContains(
            response,
            'Las observaciones logísticas no pueden superar los 300 caracteres.',
        )
        self.assertEqual(ModificacionCotizacion.objects.count(), 0)
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.direccion_entrega, 'Calle Original 123')
        self.assertEqual(self.evento.observaciones, 'Montaje inicial')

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

    def test_approved_order_rejects_a_past_delivery_date(self):
        fecha_pasada = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            self._datos_modificacion(
                [str(self.producto.id)],
                ['3'],
                fecha_evento=fecha_pasada,
            ),
            follow=True,
        )

        self.assertContains(response, 'La fecha de entrega no puede ser anterior a hoy.')
        self.evento.refresh_from_db()
        self.assertEqual(str(self.evento.fecha_evento), '2026-12-20')
        self.assertEqual(self.cotizacion.detalles.get().cantidad_raciones, 2)

    def test_unavailable_product_cannot_be_added_to_an_approved_order(self):
        producto_no_disponible = Menu.objects.create(
            nombre_producto='Producto no disponible para pedido',
            precio_unitario=9000,
            estado_producto=False,
        )
        response = self.client.get(
            reverse('modificar_pedido_evento', args=[self.evento.id])
        )
        self.assertNotContains(response, producto_no_disponible.nombre_producto)

        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            self._datos_modificacion(
                [str(producto_no_disponible.id)],
                ['1'],
            ),
            follow=True,
        )

        self.assertContains(response, 'Uno de los productos ya no está disponible.')
        self.assertEqual(ModificacionCotizacion.objects.count(), 0)
        self.assertEqual(self.cotizacion.detalles.get().menu_id, self.producto.id)

    def test_approved_order_under_48_hours_requires_confirmation_but_can_continue(self):
        fecha_entrega = timezone.localtime(timezone.now()) + timedelta(hours=24)
        datos = self._datos_modificacion(
            [str(self.producto.id)],
            ['3'],
            fecha_evento=fecha_entrega.date().isoformat(),
            hora_entrega=fecha_entrega.strftime('%H:%M'),
        )

        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            datos,
            follow=True,
        )
        self.assertContains(
            response,
            'La entrega es con menos de 48 horas de anticipación.',
        )
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.detalles.get().cantidad_raciones, 2)

        datos['confirmar_poca_anticipacion'] = 'si'
        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            datos,
        )

        self.assertRedirects(
            response,
            reverse('detalle_evento', args=[self.evento.id]),
        )
        self.evento.refresh_from_db()
        self.assertEqual(self.evento.fecha_evento, fecha_entrega.date())

    def test_approved_order_modification_rejects_quantity_above_99(self):
        response = self.client.post(
            reverse('modificar_pedido_evento', args=[self.evento.id]),
            self._datos_modificacion([str(self.producto.id)], ['100']),
            follow=True,
        )

        self.assertContains(response, 'La cantidad máxima por producto es 99.')
        self.assertEqual(self.cotizacion.detalles.get().cantidad_raciones, 2)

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
