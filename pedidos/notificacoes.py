"""E-mails de pedidos: aviso de novo pedido ao produtor e de mudança de status
ao comprador. Uma falha no envio não desfaz o pedido: só fica registrada no log."""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

logger = logging.getLogger(__name__)


def _enviar(destinatario, assunto, template, contexto):
    if not destinatario:
        logger.warning("E-mail não enviado (%s): destinatário sem e-mail.", assunto)
        return False
    corpo = render_to_string(template, contexto)
    try:
        send_mail(assunto, corpo, settings.DEFAULT_FROM_EMAIL, [destinatario])
        return True
    except Exception:  # SMTP fora do ar, credencial errada etc.
        logger.exception("Falha ao enviar e-mail '%s' para %s.", assunto, destinatario)
        return False


def novo_pedido(request, pedido):
    """Avisa o produtor que ele recebeu um pedido."""
    return _enviar(
        pedido.produtor.usuario.email,
        f"ValeFruta: novo pedido {pedido.codigo}",
        "pedidos/emails/novo_pedido.txt",
        {"pedido": pedido, "itens": pedido.itens.select_related("lote__cultura"),
         "link": request.build_absolute_uri(reverse("detalhe_pedido", args=[pedido.codigo]))},
    )


def status_alterado(request, pedido):
    """Avisa o comprador que o status do pedido mudou."""
    return _enviar(
        pedido.comprador.usuario.email,
        f"ValeFruta: pedido {pedido.codigo} {pedido.get_status_display().lower()}",
        "pedidos/emails/status_pedido.txt",
        {"pedido": pedido,
         "link": request.build_absolute_uri(reverse("detalhe_pedido", args=[pedido.codigo]))},
    )
