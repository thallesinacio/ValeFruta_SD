"""Cotação do dólar e do euro, consumida da AwesomeAPI (API externa REST).

Documentação: https://docs.awesomeapi.com.br/api-de-moedas
Exemplo de resposta de GET /json/last/USD-BRL,EUR-BRL:

    {"USDBRL": {"code": "USD", "codein": "BRL", "bid": "5.2279", "ask": "5.2285",
                "create_date": "2020-06-02 11:55:53", ...},
     "EURBRL": {...}}

bid = compra, ask = venda. Os valores vêm como texto e viram Decimal.
As cotações são guardadas no model CotacaoCambio (uma por moeda por dia).
Se a API não responder, o site continua funcionando com a última cotação salva.
"""

import json
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation
from urllib.error import URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError

from .models import CotacaoCambio

logger = logging.getLogger(__name__)

URL_API = "https://economia.awesomeapi.com.br/json/last/USD-BRL,EUR-BRL"
FONTE = "AwesomeAPI"
MOEDAS = ("USD", "EUR")
TIMEOUT_SEGUNDOS = 5
# no máximo uma tentativa automática a cada 10 minutos, para uma API fora do ar
# não deixar o catálogo lento
INTERVALO_TENTATIVAS = 10 * 60


class ErroCotacao(Exception):
    """A API não respondeu ou respondeu algo inesperado."""


def buscar_na_api(timeout=TIMEOUT_SEGUNDOS):
    """Chama a API e devolve {"USD": {"compra", "venda", "data"}, "EUR": {...}}."""
    pedido = Request(URL_API, headers={"User-Agent": "ValeFruta/1.0", "Accept": "application/json"})
    try:
        with urlopen(pedido, timeout=timeout) as resposta:
            dados = json.loads(resposta.read().decode("utf-8"))
    except (URLError, TimeoutError, OSError, ValueError) as erro:
        raise ErroCotacao(f"Não foi possível consultar a AwesomeAPI: {erro}") from erro

    cotacoes = {}
    for moeda in MOEDAS:
        item = dados.get(f"{moeda}BRL")
        if not item:
            raise ErroCotacao(f"A resposta da API não trouxe {moeda}.")
        try:
            cotacoes[moeda] = {
                "compra": Decimal(item["bid"]),
                "venda": Decimal(item["ask"]),
                "data": datetime.strptime(item["create_date"], "%Y-%m-%d %H:%M:%S").date(),
            }
        except (KeyError, InvalidOperation, ValueError) as erro:
            raise ErroCotacao(f"Resposta inesperada da API para {moeda}: {item}") from erro
    return cotacoes


def atualizar_cotacoes(timeout=TIMEOUT_SEGUNDOS):
    """Busca na API e grava (ou atualiza) a cotação do dia de cada moeda.
    Devolve a lista de CotacaoCambio salvas. Levanta ErroCotacao se falhar."""
    salvas = []
    for moeda, valor in buscar_na_api(timeout).items():
        cotacao, _ = CotacaoCambio.objects.get_or_create(
            moeda=moeda, data=valor["data"],
            defaults={"compra": valor["compra"], "venda": valor["venda"], "fonte": FONTE},
        )
        cotacao.compra, cotacao.venda, cotacao.fonte = valor["compra"], valor["venda"], FONTE
        try:
            cotacao.full_clean()
        except ValidationError as erro:
            raise ErroCotacao(f"Cotação de {moeda} inválida: {erro.messages}") from erro
        cotacao.save()
        salvas.append(cotacao)
    return salvas


def cotacoes_atuais():
    """Última cotação de cada moeda, para mostrar nas páginas.

    Consulta a API no máximo uma vez a cada 10 minutos; entre uma consulta e
    outra, usa o que está no banco. A cotação salva pode ser de um dia
    anterior (no fim de semana e em feriados o câmbio não tem cotação nova).
    Se a última consulta falhou, "falhou" vem True e a página avisa.
    Formato: {"USD": CotacaoCambio, "EUR": ..., "falhou": bool}
    """
    automatica = getattr(settings, "COTACAO_BUSCA_AUTOMATICA", True)
    if automatica and cache.add("cotacao:tentativa", True, INTERVALO_TENTATIVAS):
        try:
            atualizar_cotacoes(timeout=3)
            cache.delete("cotacao:falhou")
        except ErroCotacao as erro:
            logger.warning("%s Usando a última cotação salva.", erro)
            cache.set("cotacao:falhou", True, INTERVALO_TENTATIVAS)

    resultado = {moeda: CotacaoCambio.objects.filter(moeda=moeda).order_by("-data").first()
                 for moeda in MOEDAS}
    resultado["falhou"] = bool(cache.get("cotacao:falhou"))
    return resultado
