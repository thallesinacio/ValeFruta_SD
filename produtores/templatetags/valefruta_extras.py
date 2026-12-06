"""Filtros de template do ValeFruta."""

from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django import template
from django.utils import timezone
from django.utils.timesince import timesince

register = template.Library()


@register.filter
def tempo_atras(valor):
    """Data/hora relativa em português: "agora", "há 5 minutos", "há 2 meses".

    Substitui o naturaltime do django.contrib.humanize, cuja tradução pt-BR no
    Django 3.2 (versão da VM da disciplina) junta as palavras a partir de
    "dias" ("2meses, 2semanasatrás"). Mostra só a maior unidade.
    """
    if not isinstance(valor, datetime):
        return valor
    agora = timezone.now() if timezone.is_aware(valor) else datetime.now()
    if agora - valor < timedelta(minutes=1):
        return "agora"
    return "há " + timesince(valor, agora).split(",")[0]


@register.filter
def em_moeda(preco_reais, cotacao):
    """Converte um preço em reais para a moeda da cotação (usa o valor de venda).
    Uso: {{ lote.preco_kg|em_moeda:cotacoes.USD|floatformat:2 }}"""
    if not cotacao or not cotacao.venda:
        return ""
    return (preco_reais / cotacao.venda).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
