from django.urls import path
from django.contrib.auth import views as auth_views
from . import views_cotizador, views_agenda, views_catalogo

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),

    path('', views_agenda.vista_agenda, name='agenda'),
    path('evento/<int:evento_id>/', views_agenda.detalle_evento, name='detalle_evento'),
    path('evento/<int:evento_id>/abono/', views_agenda.registrar_abono, name='registrar_abono'),
    path(
        'evento/<int:evento_id>/modificar/',
        views_cotizador.modificar_pedido_evento,
        name='modificar_pedido_evento',
    ),

    path('cotizaciones/', views_cotizador.vista_cotizaciones, name='cotizaciones'),
    path('cotizaciones/nueva/', views_cotizador.crear_cotizacion, name='crear_cotizacion'),
    path(
        'cotizaciones/<int:cotizacion_id>/',
        views_cotizador.detalle_cotizacion,
        name='detalle_cotizacion',
    ),
    path('cotizaciones/<int:cotizacion_id>/editar/', views_cotizador.editar_cotizacion, name='editar_cotizacion'),
    path(
        'cotizaciones/<int:cotizacion_id>/cerrar/',
        views_cotizador.cerrar_cotizacion,
        name='cerrar_cotizacion',
    ),

    path('catalogo/', views_catalogo.vista_catalogo, name='catalogo'),
    path('catalogo/nuevo/', views_catalogo.crear_producto, name='crear_producto'),
    path('catalogo/<int:menu_id>/editar/', views_catalogo.editar_producto, name='editar_producto'),
    path('catalogo/<int:menu_id>/estado/', views_catalogo.cambiar_estado_producto, name='cambiar_estado_producto'),
    path(
        'catalogo/<int:menu_id>/visibilidad/',
        views_catalogo.cambiar_visibilidad_producto,
        name='cambiar_visibilidad_producto',
    ),
]