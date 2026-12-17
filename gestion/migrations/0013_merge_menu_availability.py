from django.db import migrations


def merge_availability(apps, schema_editor):
    Menu = apps.get_model('gestion', 'Menu')
    Menu.objects.using(schema_editor.connection.alias).filter(
        visible_en_catalogo=False,
    ).update(estado_producto=False)


def restore_visibility(apps, schema_editor):
    Menu = apps.get_model('gestion', 'Menu')
    Menu.objects.using(schema_editor.connection.alias).update(
        visible_en_catalogo=True,
    )


class Migration(migrations.Migration):

    dependencies = [
        ('gestion', '0012_menu_visible_en_catalogo'),
    ]

    operations = [
        migrations.RunPython(merge_availability, restore_visibility),
        migrations.RemoveField(
            model_name='menu',
            name='visible_en_catalogo',
        ),
    ]
