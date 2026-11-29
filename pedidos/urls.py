from django.urls import path

from . import views

urlpatterns = [
    path("cadastro/comprador/", views.cadastro_comprador, name="cadastro_comprador"),

    # carrinho (funciona sem login, guardado na sessão)
    path("carrinho/", views.ver_carrinho, name="carrinho"),
    path("carrinho/adicionar/<int:lote_id>/", views.adicionar_ao_carrinho, name="adicionar_ao_carrinho"),
    path("carrinho/atualizar/", views.atualizar_carrinho, name="atualizar_carrinho"),
    path("carrinho/finalizar/", views.finalizar_pedido, name="finalizar_pedido"),

    # pedidos
    path("pedidos/", views.meus_pedidos, name="meus_pedidos"),
    path("pedidos/recebidos/", views.pedidos_recebidos, name="pedidos_recebidos"),
    path("pedidos/<str:codigo>/", views.detalhe_pedido, name="detalhe_pedido"),
    path("pedidos/<str:codigo>/status/", views.mudar_status, name="mudar_status"),
    path("pedidos/<str:codigo>/avaliar/", views.avaliar_pedido, name="avaliar_pedido"),
]
