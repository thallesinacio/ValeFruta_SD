"""Views do app pedidos: cadastro de comprador, carrinho (sessão anônima),
finalização do pedido, listas, mudança de status e avaliação."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Value
from django.db.models.functions import Coalesce, Least
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from produtores.contas import cadastrar_conta
from produtores.models import Lote, lotes_a_venda
from produtores.perfis import COMPRADOR, PRODUTOR, comprador_de, kg, perfil_obrigatorio, produtor_de
from produtores.utils import dados_enviados, proxima_url, salvar_com_codigo_unico

from . import notificacoes
from .carrinho import QTD_MINIMA, Carrinho
from .forms import AdicionarCarrinhoForm, AvaliacaoForm, CompradorForm, FinalizarPedidoForm
from .models import Avaliacao, ItemPedido, Pedido

PEDIDOS_POR_PAGINA = 10
DIAS_ENTREGA_SUGERIDA = 3


def total_dos_grupos(grupos):
    """Soma dos subtotais de todos os produtores do carrinho."""
    return sum((grupo["total"] for grupo in grupos), Decimal("0"))


# --------------------------------------------------------------------------- #
# Cadastro do comprador
# --------------------------------------------------------------------------- #

def cadastro_comprador(request):
    def ao_concluir(comprador):
        messages.success(request, f"Bem-vindo(a), {comprador.nome}! Sua conta de comprador foi criada.")
        return redirect(proxima_url(request, reverse("catalogo")))

    return cadastrar_conta(request, CompradorForm, "Cadastro de comprador", ao_concluir)


# --------------------------------------------------------------------------- #
# Carrinho (sessão anônima)
# --------------------------------------------------------------------------- #

def ver_carrinho(request):
    itens = Carrinho(request).itens()
    grupos = Carrinho.agrupar_por_produtor(itens)
    return render(request, "pedidos/carrinho.html", {
        "grupos": grupos,
        "total": total_dos_grupos(grupos),
        "tem_problema": any(item["problema"] for item in itens),
    })


@require_POST
def adicionar_ao_carrinho(request, lote_id):
    lote = get_object_or_404(lotes_a_venda(), pk=lote_id)
    if produtor_de(request.user):
        messages.error(request, "Contas de produtor não fazem compras. Entre com uma conta de comprador.")
        return redirect("detalhe_lote", pk=lote.pk)

    carrinho = Carrinho(request)
    ja_no_carrinho = carrinho.quantidade_de(lote.pk)
    form = AdicionarCarrinhoForm(request.POST, lote=lote, ja_no_carrinho=ja_no_carrinho)
    if not form.is_valid():
        for erro in form.errors.get("quantidade", []):
            messages.error(request, erro)
        return redirect("detalhe_lote", pk=lote.pk)

    quantidade = form.cleaned_data["quantidade"]
    carrinho.definir(lote.pk, ja_no_carrinho + quantidade)
    messages.success(request, f"{kg(quantidade)} de {lote.cultura} adicionados ao carrinho.")
    return redirect("carrinho")


def _atualizar_item(request, carrinho, lote):
    """Aplica a quantidade digitada (ou a remoção) de um item do carrinho."""
    if f"remover_{lote.pk}" in request.POST:
        carrinho.remover(lote.pk)
        messages.info(request, f"{lote.cultura} ({lote.codigo}) removido do carrinho.")
        return

    valor = request.POST.get(f"qtd_{lote.pk}")
    if valor is None:
        return
    try:
        quantidade = Decimal(valor.replace(",", "."))
    except InvalidOperation:
        messages.error(request, f"Quantidade inválida para {lote.codigo}.")
        return

    if quantidade <= 0:
        carrinho.remover(lote.pk)
    elif quantidade < QTD_MINIMA:
        messages.error(request, f"A quantidade mínima é {kg(QTD_MINIMA)} ({lote.codigo}).")
    elif quantidade > lote.quantidade_disponivel_kg:
        messages.error(request, f"Só há {kg(lote.quantidade_disponivel_kg)} disponíveis em {lote.codigo}.")
    else:
        carrinho.definir(lote.pk, quantidade)


@require_POST
def atualizar_carrinho(request):
    carrinho = Carrinho(request)
    for item in carrinho.itens():
        _atualizar_item(request, carrinho, item["lote"])
    return redirect("carrinho")


# --------------------------------------------------------------------------- #
# Finalizar pedido
# --------------------------------------------------------------------------- #

def gerar_codigo_pedido():
    """Código do pedido: PD + ano/mês + sequência geral (PD2612-01201)."""
    agora = timezone.localtime()
    seq = Pedido.objects.count() + 1
    while Pedido.objects.filter(codigo__endswith=f"-{seq:05d}").exists():
        seq += 1
    return f"PD{agora:%y%m}-{seq:05d}"


def finalizar_pedido(request):
    carrinho = Carrinho(request)
    if not len(carrinho):
        messages.info(request, "Seu carrinho está vazio.")
        return redirect("catalogo")
    if not request.user.is_authenticated:
        messages.info(request, "Entre na sua conta de comprador (ou crie uma) para finalizar o pedido. "
                               "Seu carrinho fica guardado.")
        return redirect(f"{reverse('login')}?next={reverse('finalizar_pedido')}")
    comprador = comprador_de(request.user)
    if comprador is None:
        messages.error(request, "Só contas de comprador podem finalizar pedidos.")
        return redirect("carrinho")

    itens = carrinho.itens()
    if any(item["problema"] for item in itens):
        messages.error(request, "Ajuste os itens com problema antes de finalizar.")
        return redirect("carrinho")
    grupos = Carrinho.agrupar_por_produtor(itens)

    form = FinalizarPedidoForm(dados_enviados(request), initial={
        "endereco_entrega": f"{comprador.endereco}, {comprador.municipio}-{comprador.uf}",
        "data_entrega_prevista": timezone.localdate() + timedelta(days=DIAS_ENTREGA_SUGERIDA),
    })
    if request.method == "POST":
        if form.is_valid():
            return _registrar_pedidos(request, carrinho, comprador, grupos, form.cleaned_data)
        messages.error(request, "Não foi possível finalizar. Corrija os erros abaixo.")
    return render(request, "pedidos/finalizar.html", {
        "form": form, "grupos": grupos, "total": total_dos_grupos(grupos),
    })


def _registrar_pedidos(request, carrinho, comprador, grupos, dados):
    """Grava os pedidos, esvazia o carrinho e avisa os produtores por e-mail."""
    try:
        pedidos = criar_pedidos(comprador, grupos, dados)
    except ValidationError as erro:
        for mensagem in erro.messages:
            messages.error(request, mensagem)
        return redirect("carrinho")

    carrinho.limpar()
    for pedido in pedidos:
        if not notificacoes.novo_pedido(request, pedido):
            messages.warning(request, f"Pedido {pedido.codigo} registrado, mas não foi possível "
                                      "avisar o produtor por e-mail.")
    plural = "s" if len(pedidos) > 1 else ""
    codigos = ", ".join(pedido.codigo for pedido in pedidos)
    messages.success(request, f"Pedido{plural} {codigos} enviado{plural} ao produtor. Aguarde a confirmação.")
    return redirect("meus_pedidos")


@transaction.atomic
def criar_pedidos(comprador, grupos, dados):
    """Cria um pedido por produtor e baixa o estoque dos lotes. Tudo ou nada:
    se algum lote não tiver mais a quantidade, nenhum pedido é criado."""
    pedidos = []
    for grupo in grupos:
        pedido = Pedido(
            comprador=comprador, produtor=grupo["produtor"],
            forma_pagamento=dados["forma_pagamento"], endereco_entrega=dados["endereco_entrega"],
            data_entrega_prevista=dados["data_entrega_prevista"], observacoes=dados["observacoes"],
        )
        pedido.full_clean(exclude=["codigo"])  # o código é gerado ao salvar
        salvar_com_codigo_unico(pedido, gerar_codigo_pedido)
        for item in grupo["itens"]:
            _adicionar_item(pedido, item["lote"].pk, item["quantidade"])
        pedidos.append(pedido)
    return pedidos


def _adicionar_item(pedido, lote_id, quantidade):
    """Grava um item do pedido e baixa o estoque do lote."""
    # relê o lote com trava de linha (SELECT ... FOR UPDATE no PostgreSQL):
    # outro comprador do mesmo lote espera esta transação terminar
    lote = Lote.objects.select_for_update().get(pk=lote_id)
    item = ItemPedido(pedido=pedido, lote=lote, quantidade_kg=quantidade, preco_unitario=lote.preco_kg)
    try:
        item.full_clean()
    except ValidationError as erro:
        raise ValidationError([f"{lote.codigo}: {mensagem}" for mensagem in erro.messages]) from erro
    item.save()
    baixar_estoque(lote, quantidade)


def baixar_estoque(lote, quantidade):
    """Baixa o estoque no próprio banco, numa única instrução:

        UPDATE lote SET disponivel = disponivel - qtd WHERE id = ... AND disponivel >= qtd

    A conta é feita pelo banco (F), não em Python, e a condição do WHERE
    garante que nunca se vende mais do que há, mesmo sem a trava de linha."""
    baixou = (Lote.objects
              .filter(pk=lote.pk, quantidade_disponivel_kg__gte=quantidade)
              .update(quantidade_disponivel_kg=F("quantidade_disponivel_kg") - quantidade))
    if not baixou:
        raise ValidationError(f"{lote.codigo}: estoque insuficiente (outro comprador pode ter levado antes).")
    Lote.objects.filter(pk=lote.pk, quantidade_disponivel_kg__lte=0).update(status=Lote.Status.ESGOTADO)


def devolver_estoque(pedido):
    """Pedido cancelado: a quantidade volta para os lotes, também com F().
    Least() garante que o disponível não passe do colhido."""
    for item in pedido.itens.all():
        lote = Lote.objects.filter(pk=item.lote_id)
        lote.update(quantidade_disponivel_kg=Least(F("quantidade_disponivel_kg") + item.quantidade_kg,
                                                   F("quantidade_kg")))
        (lote.filter(status=Lote.Status.ESGOTADO, quantidade_disponivel_kg__gt=0)
         .update(status=Lote.Status.DISPONIVEL))


# --------------------------------------------------------------------------- #
# Listas e detalhe de pedidos
# --------------------------------------------------------------------------- #

def _listar_pedidos(request, pedidos, template, contexto_extra):
    """Lista paginada com abas por status (usada pelo comprador e pelo produtor)."""
    status = request.GET.get("status", "")
    contagem = dict(pedidos.order_by().values_list("status").annotate(n=Count("id")))
    if status in Pedido.Status.values:
        pedidos = pedidos.filter(status=status)

    total_com_frete = ExpressionWrapper(
        Coalesce(F("total_anotado"), Value(Decimal("0"))) + F("valor_frete"),
        output_field=DecimalField(max_digits=14, decimal_places=2))
    pedidos = pedidos.com_totais().annotate(total_com_frete=total_com_frete)
    pagina = Paginator(pedidos.order_by("-data_pedido", "-pk"),
                       PEDIDOS_POR_PAGINA).get_page(request.GET.get("pagina"))

    abas = [{"valor": valor, "rotulo": rotulo, "total": contagem.get(valor, 0)}
            for valor, rotulo in Pedido.Status.choices]
    return render(request, template, {
        "pagina": pagina, "status": status, "abas": abas, "total_geral": sum(contagem.values()),
        "parametros": f"status={status}" if status else "", **contexto_extra,
    })


@perfil_obrigatorio(COMPRADOR)
def meus_pedidos(request, comprador):
    pedidos = comprador.pedidos.select_related("produtor")
    return _listar_pedidos(request, pedidos, "pedidos/meus_pedidos.html", {"comprador": comprador})


@perfil_obrigatorio(PRODUTOR)
def pedidos_recebidos(request, produtor):
    pedidos = produtor.pedidos_recebidos.select_related("comprador")
    return _listar_pedidos(request, pedidos, "pedidos/pedidos_recebidos.html", {"produtor": produtor})


def _pedido_do_usuario(request, codigo):
    """Pedido que o usuário pode ver (comprador, produtor ou equipe), senão 403."""
    pedido = get_object_or_404(
        Pedido.objects.select_related("comprador__usuario", "produtor__usuario"), codigo=codigo)
    eh_comprador = pedido.comprador.usuario_id == request.user.id
    eh_produtor = pedido.produtor.usuario_id == request.user.id
    if not (eh_comprador or eh_produtor or request.user.is_staff):
        raise PermissionDenied
    return pedido, eh_comprador, eh_produtor


# ações do produtor: status atual -> {ação: (novo status, rótulo do botão)}
ACOES_PRODUTOR = {
    Pedido.Status.PENDENTE: {"aceitar": (Pedido.Status.ACEITO, "Aceitar pedido"),
                             "recusar": (Pedido.Status.CANCELADO, "Recusar")},
    Pedido.Status.ACEITO: {"enviar": (Pedido.Status.EM_TRANSPORTE, "Saiu para entrega"),
                           "recusar": (Pedido.Status.CANCELADO, "Cancelar pedido")},
    Pedido.Status.EM_TRANSPORTE: {"entregar": (Pedido.Status.ENTREGUE, "Marcar como entregue")},
}


def _novo_status(pedido, acao, eh_comprador, eh_produtor):
    """Próximo status para a ação pedida, ou None se ela não vale no status atual."""
    if eh_produtor and acao in ACOES_PRODUTOR.get(pedido.status, {}):
        return ACOES_PRODUTOR[pedido.status][acao][0]
    if eh_comprador and acao == "cancelar" and pedido.status == Pedido.Status.PENDENTE:
        return Pedido.Status.CANCELADO
    return None


@login_required
def detalhe_pedido(request, codigo):
    pedido, eh_comprador, eh_produtor = _pedido_do_usuario(request, codigo)
    avaliacao = Avaliacao.objects.filter(pedido=pedido).first()
    acoes = []
    if eh_produtor:
        acoes = [(acao, rotulo) for acao, (_, rotulo) in ACOES_PRODUTOR.get(pedido.status, {}).items()]
    return render(request, "pedidos/detalhe_pedido.html", {
        "pedido": pedido,
        "itens": pedido.itens.select_related("lote__cultura", "lote__propriedade"),
        "avaliacao": avaliacao,
        "eh_comprador": eh_comprador,
        "eh_produtor": eh_produtor,
        "acoes": acoes,
        "pode_cancelar": eh_comprador and pedido.status == Pedido.Status.PENDENTE,
        "pode_avaliar": eh_comprador and pedido.status == Pedido.Status.ENTREGUE and avaliacao is None,
    })


@login_required
@require_POST
def mudar_status(request, codigo):
    pedido, eh_comprador, eh_produtor = _pedido_do_usuario(request, codigo)
    acao = request.POST.get("acao")

    with transaction.atomic():
        # Relê o pedido travado: se o comprador e o produtor (ou dois cliques)
        # mudarem o status ao mesmo tempo, o segundo espera o primeiro terminar
        # e já enxerga o status novo. Assim o estoque não é devolvido duas vezes.
        pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
        novo_status = _novo_status(pedido, acao, eh_comprador, eh_produtor)
        if novo_status is not None:
            _aplicar_status(pedido, novo_status)

    if novo_status is None:
        messages.error(request, "Esta ação não é permitida para o pedido no status atual.")
        return redirect("detalhe_pedido", codigo=codigo)

    messages.success(request, f"Pedido {pedido.codigo}: {pedido.get_status_display().lower()}.")
    if eh_produtor and not notificacoes.status_alterado(request, pedido):
        messages.warning(request, "Não foi possível avisar o comprador por e-mail.")
    return redirect("detalhe_pedido", codigo=codigo)


def _aplicar_status(pedido, novo_status):
    """Grava o novo status; cancelar devolve o estoque e entregar registra a data."""
    if novo_status == Pedido.Status.CANCELADO:
        devolver_estoque(pedido)
    pedido.status = novo_status
    if novo_status == Pedido.Status.ENTREGUE:
        pedido.data_entrega = timezone.localdate()
    pedido.save(update_fields=["status", "data_entrega"])


@login_required
def avaliar_pedido(request, codigo):
    pedido, eh_comprador, _ = _pedido_do_usuario(request, codigo)
    if not eh_comprador:
        raise PermissionDenied
    if pedido.status != Pedido.Status.ENTREGUE:
        messages.error(request, "Só é possível avaliar pedidos entregues.")
        return redirect("detalhe_pedido", codigo=codigo)
    if Avaliacao.objects.filter(pedido=pedido).exists():
        messages.info(request, "Este pedido já foi avaliado.")
        return redirect("detalhe_pedido", codigo=codigo)

    form = AvaliacaoForm(dados_enviados(request))
    form.instance.pedido = pedido
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, f"Obrigado! Sua avaliação de {pedido.produtor} foi registrada.")
            return redirect("detalhe_pedido", codigo=codigo)
        messages.error(request, "Não foi possível salvar a avaliação. Corrija os erros abaixo.")
    return render(request, "pedidos/avaliar.html", {"form": form, "pedido": pedido})
