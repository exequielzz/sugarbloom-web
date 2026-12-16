from django.db import models

from decimal import Decimal
from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError


class Cliente(models.Model):
    MAX_NOMBRE = 100
    MAX_TELEFONO = 20
    MAX_CORREO = 100
    TIPO_CHOICES = [
        ('PARTICULAR', 'Particular (Exento / Neto)'),
        ('EMPRESA', 'Empresa (+19% IVA desglosado)'),
    ]
    nombre = models.CharField(max_length=MAX_NOMBRE)
    telefono = models.CharField(max_length=MAX_TELEFONO, blank=True)
    correo = models.EmailField(max_length=MAX_CORREO, blank=True)
    tipo_cliente = models.CharField(max_length=20, choices=TIPO_CHOICES, default='PARTICULAR')

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_cliente_display()})"


class Menu(models.Model):
    MAX_PRECIO_UNITARIO = 1_000_000

    nombre_producto = models.CharField(max_length=100)
    categoria = models.CharField(max_length=50, default='Banquetería', blank=True)
    descripcion = models.TextField(blank=True)
    precio_unitario = models.PositiveIntegerField()
    estado_producto = models.BooleanField(default=True)
    visible_en_catalogo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.nombre_producto} (${self.precio_unitario:,})"


class Cotizacion(models.Model):
    MAX_DIRECCION = 150
    MAX_OBSERVACIONES = 300
    ESTADO_CHOICES = [
        ('PENDIENTE', 'Pendiente'),
        ('APROBADA', 'Aprobada y Agendada'),
        ('RECHAZADA', 'Rechazada'),
        ('CANCELADA', 'Cancelada'),
    ]
    codigo = models.CharField(max_length=20, unique=True)  # Ej: COT-2026-054
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name='cotizaciones')
    fecha_emision = models.DateField(auto_now_add=True)
    subtotal = models.PositiveIntegerField(default=0)
    iva = models.PositiveIntegerField(default=0)
    monto_total = models.PositiveIntegerField(default=0)
    estado_cotizacion = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='PENDIENTE')
    fecha_evento = models.DateField(null=True, blank=True)
    hora_entrega = models.TimeField(null=True, blank=True)
    direccion_entrega = models.CharField(max_length=MAX_DIRECCION, blank=True)
    observaciones = models.TextField(blank=True, max_length=MAX_OBSERVACIONES)
    motivo_cierre = models.CharField(max_length=500, blank=True)
    resolucion_abonos = models.TextField(blank=True)
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    usuario_cierre = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='cierres_cotizaciones',
    )

    def recalcular_totales(self):
        suma = sum(item.subtotal for item in self.detalles.all())
        self.subtotal = suma
        if self.cliente.tipo_cliente == 'EMPRESA':
            self.iva = round(suma * 0.19)
        else:
            self.iva = 0
        self.monto_total = self.subtotal + self.iva
        self.save()


class Detalle(models.Model):
    MAX_CANTIDAD_PRODUCTO = 99

    cotizacion = models.ForeignKey(Cotizacion, on_delete=models.CASCADE, related_name='detalles')
    menu = models.ForeignKey(Menu, on_delete=models.PROTECT)
    cantidad_raciones = models.PositiveIntegerField()
    # Congela el precio del menú al momento de cotizar (cumple PI-02)
    precio_unitario_aplicado = models.PositiveIntegerField()
    subtotal = models.PositiveIntegerField()
    atributos_seleccionados = models.JSONField(default=list, blank=True)
    nombre_producto_aplicado = models.CharField(max_length=100, blank=True, default='')

    def save(self, *args, **kwargs):
        if self.cantidad_raciones <= 0:
            raise ValidationError("La cantidad debe ser mayor a cero.")
        if self.cantidad_raciones > self.MAX_CANTIDAD_PRODUCTO:
            raise ValidationError("La cantidad máxima por producto es 99.")
        if not self.precio_unitario_aplicado:
            self.precio_unitario_aplicado = self.menu.precio_unitario
        if not self.nombre_producto_aplicado:
            self.nombre_producto_aplicado = self.menu.nombre_producto
        self.subtotal = self.cantidad_raciones * self.precio_unitario_aplicado
        super().save(*args, **kwargs)


class Evento(models.Model):
    MAX_DIRECCION = Cotizacion.MAX_DIRECCION
    MAX_OBSERVACIONES = Cotizacion.MAX_OBSERVACIONES
    ESTADO_CHOICES = [
        ('AGENDADO', 'Agendado'),
        ('CANCELADO', 'Cancelado'),
    ]
    cotizacion = models.OneToOneField(Cotizacion, on_delete=models.PROTECT, related_name='evento')
    fecha_evento = models.DateField()
    hora_entrega = models.TimeField()
    direccion_entrega = models.CharField(max_length=MAX_DIRECCION)
    observaciones = models.TextField(blank=True, max_length=MAX_OBSERVACIONES)
    estado_evento = models.CharField(
        max_length=30,
        choices=ESTADO_CHOICES,
        default='AGENDADO',
    )

    @property
    def total_abonado(self):
        return sum(p.monto_abonado for p in self.pagos.all())

    @property
    def saldo_pendiente(self):
        return max(self.cotizacion.monto_total - self.total_abonado, 0)

    @property
    def excedente_abonos(self):
        return max(self.total_abonado - self.cotizacion.monto_total, 0)


class ModificacionCotizacion(models.Model):
    cotizacion = models.ForeignKey(
        Cotizacion,
        on_delete=models.PROTECT,
        related_name='modificaciones',
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='modificaciones_cotizaciones',
    )
    creado_en = models.DateTimeField(auto_now_add=True)
    motivo = models.CharField(max_length=500)
    total_anterior = models.PositiveIntegerField()
    total_nuevo = models.PositiveIntegerField()
    pedido_anterior = models.JSONField(default=dict)
    pedido_nuevo = models.JSONField(default=dict)

    class Meta:
        ordering = ['-creado_en', '-id']


class PagoAbono(models.Model):
    METODO_CHOICES = [
        ('TRANSFERENCIA', 'Transferencia bancaria'),
        ('EFECTIVO', 'Efectivo'),
        ('DEBITO_CREDITO', 'Tarjeta débito/crédito'),
    ]
    evento = models.ForeignKey(Evento, on_delete=models.CASCADE, related_name='pagos')
    fecha_pago = models.DateField()
    monto_abonado = models.PositiveIntegerField()
    metodo_pago = models.CharField(max_length=30, choices=METODO_CHOICES, default='TRANSFERENCIA')

    def clean(self):
        if self.monto_abonado <= 0:
            raise ValidationError("El monto del abono debe ser mayor a $0.")
        if self.monto_abonado > self.evento.saldo_pendiente:
            raise ValidationError(
                f"El abono (${self.monto_abonado:,}) excede el saldo pendiente real (${self.evento.saldo_pendiente:,})."
            )