from django.db import migrations


def copy_event_delivery_fields(apps, schema_editor):
    Cotizacion = apps.get_model('gestion', 'Cotizacion')
    Evento = apps.get_model('gestion', 'Evento')
    database = schema_editor.connection.alias

    for evento in Evento.objects.using(database).all().iterator():
        Cotizacion.objects.using(database).filter(
            pk=evento.cotizacion_id
        ).update(
            fecha_evento=evento.fecha_evento,
            hora_entrega=evento.hora_entrega,
            direccion_entrega=evento.direccion_entrega,
            observaciones=evento.observaciones,
        )


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0004_cotizacion_direccion_entrega_cotizacion_fecha_evento_and_more'),
    ]

    operations = [
        migrations.RunPython(
            copy_event_delivery_fields,
            migrations.RunPython.noop,
        ),
    ]
