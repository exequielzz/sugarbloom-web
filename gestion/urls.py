from django.urls import path
from django.contrib.auth import views as auth_views
from . import views_cotizador, views_agenda

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page='login'), name='logout'),

    path('', views_agenda.vista_agenda, name='agenda'),
    path('evento/<int:evento_id>/', views_agenda.detalle_evento, name='detalle_evento'),
    path('evento/<int:evento_id>/abono/', views_agenda.registrar_abono, name='registrar_abono'),

    path('cotizaciones/', views_cotizador.vista_cotizaciones, name='cotizaciones'),
    path('cotizaciones/nueva/', views_cotizador.crear_cotizacion, name='crear_cotizacion'),

    path('catalogo/', views_cotizador.vista_catalogo, name='catalogo'),
    path('catalogo/<int:menu_id>/actualizar/', views_cotizador.actualizar_precio_catalogo, name='actualizar_precio_catalogo'),
]