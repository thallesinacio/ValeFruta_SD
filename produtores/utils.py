"""Funções de apoio usadas pelas views dos dois apps."""

from django.db import IntegrityError, transaction
from django.utils.http import url_has_allowed_host_and_scheme

TENTATIVAS_CODIGO = 5


def dados_enviados(request):
    """Dados do formulário se a página foi enviada (POST); senão None, para
    o formulário abrir vazio, sem acusar erros."""
    return request.POST if request.method == "POST" else None


def proxima_url(request, padrao):
    """Para onde ir depois de uma ação: o ?next= (se for do próprio site) ou o padrão.
    A conferência evita o "open redirect" (mandar o usuário para outro site)."""
    destino = request.POST.get("next") or request.GET.get("next")
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}):
        return destino
    return padrao


def salvar_com_codigo_unico(objeto, gerar_codigo):
    """Gera o código sequencial e salva; se outro usuário salvou o mesmo código
    no mesmo instante (condição de corrida), o UNIQUE do banco recusa e uma
    nova tentativa é feita com o próximo número.

    O savepoint (atomic interno) desfaz só a tentativa que falhou, sem
    derrubar a transação de fora (ex.: o pedido inteiro)."""
    for _ in range(TENTATIVAS_CODIGO):
        objeto.codigo = gerar_codigo()
        try:
            with transaction.atomic():
                objeto.save()
            return objeto
        except IntegrityError:
            if not type(objeto).objects.filter(codigo=objeto.codigo).exists():
                raise  # o erro não foi o código repetido
    raise IntegrityError(f"Não foi possível gerar um código único após {TENTATIVAS_CODIGO} tentativas.")
