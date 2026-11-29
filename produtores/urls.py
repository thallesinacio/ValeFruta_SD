from django.urls import path

from . import views

urlpatterns = [
    # público
    path("", views.catalogo, name="catalogo"),
    path("catalogo/lote/<int:pk>/", views.detalhe_lote, name="detalhe_lote"),
    path("inicio/", views.inicio, name="inicio"),
    path("cadastro/", views.escolher_cadastro, name="cadastro"),
    path("cadastro/produtor/", views.cadastro_produtor, name="cadastro_produtor"),

    # área do produtor
    path("lotes/", views.lista_lotes, name="lista_lotes"),
    path("lotes/novo/", views.novo_lote, name="novo_lote"),
    path("propriedades/", views.lista_propriedades, name="lista_propriedades"),
    path("propriedades/nova/", views.editar_propriedade, name="nova_propriedade"),
    path("propriedades/<int:pk>/editar/", views.editar_propriedade, name="editar_propriedade"),
]
