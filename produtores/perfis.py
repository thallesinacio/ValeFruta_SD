"""Descobre se o usuário logado é produtor, comprador ou nenhum dos dois."""


def produtor_de(usuario):
    if not usuario.is_authenticated:
        return None
    from .models import Produtor
    try:
        return usuario.produtor
    except Produtor.DoesNotExist:
        return None


def comprador_de(usuario):
    if not usuario.is_authenticated:
        return None
    from pedidos.models import Comprador
    try:
        return usuario.comprador
    except Comprador.DoesNotExist:
        return None


def kg(valor):
    """Quantidade formatada para mensagens: 2460.00 -> "2.460 kg"."""
    from django.contrib.humanize.templatetags.humanize import intcomma
    from django.template.defaultfilters import floatformat
    return f"{intcomma(floatformat(valor, -2))} kg"
