from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from produtores.forms import UsuarioForm
from produtores.models import Lote, lotes_a_venda
from produtores.perfis import comprador_de, kg, produtor_de
from produtores.views import proxima_url

from . import notificacoes
from .carrinho import Carrinho
from .forms import AdicionarCarrinhoForm, AvaliacaoForm, CompradorForm, FinalizarPedidoForm
from .models import Avaliacao, ItemPedido, Pedido

PEDIDOS_POR_PAGINA = 10


# --------------------------------------------------------------------------- #
# Cadastro do comprador
# --------------------------------------------------------------------------- #

def cadastro_comprador(request):
    if request.method == "POST":
        usuario_form = UsuarioForm(request.POST, prefix="conta")
        perfil_form = CompradorForm(request.POST, prefix="perfil")
        if usuario_form.is_valid() and perfil_form.is_valid():
            with transaction.atomic():
                usuario = usuario_form.save()
                comprador = perfil_form.save(commit=False)
                comprador.usuario = usuario
                comprador.save()
            login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, f"Bem-vindo(a), {comprador.nome}! Sua conta de comprador foi criada.")
            return redirect(proxima_url(request, reverse("catalogo")))
        messages.error(request, "Não foi possível criar a conta. Corrija os erros abaixo.")
    else:
        usuario_form = UsuarioForm(prefix="conta")
        perfil_form = CompradorForm(prefix="perfil")
    return render(request, "contas/cadastro.html", {
        "titulo": "Cadastro de comprador", "usuario_form": usuario_form, "perfil_form": perfil_form,
        "next": request.GET.get("next", ""),
    })


# --------------------------------------------------------------------------- #
# Carrinho (sessão anônima)
# --------------------------------------------------------------------------- #

def ver_carrinho(request):
    carrinho = Carrinho(request)
    itens = carrinho.itens()
    grupos = carrinho.por_produtor(itens)
    return render(request, "pedidos/carrinho.html", {
        "grupos": grupos,
        "total": sum((g["total"] for g in grupos), Decimal("0")),
        "tem_problema": any(i["problema"] for i in itens),
    })


@require_POST
def adicionar_ao_carrinho(request, lote_id):
    lote = get_object_or_404(lotes_a_venda(), pk=lote_id)
    if produtor_de(request.user):
        messages.error(request, "Contas de produtor não fazem compras. Entre com uma conta de comprador.")
        return redirect("detalhe_lote", pk=lote.pk)

    carrinho = Carrinho(request)
    form = AdicionarCarrinhoForm(request.POST, lote=lote, ja_no_carrinho=carrinho.quantidade_de(lote.pk))
    if form.is_valid():
        nova = carrinho.quantidade_de(lote.pk) + form.cleaned_data["quantidade"]
        carrinho.definir(lote.pk, nova)
        messages.success(request, f"{kg(form.cleaned_data['quantidade'])} de {lote.cultura} adicionados ao carrinho.")
        return redirect("carrinho")
    for erro in form.errors.get("quantidade", []):
        messages.error(request, erro)
    return redirect("detalhe_lote", pk=lote.pk)


@require_POST
def atualizar_carrinho(request):
    carrinho = Carrinho(request)
    for item in carrinho.itens():
        lote = item["lote"]
        if f"remover_{lote.pk}" in request.POST:
            carrinho.remover(lote.pk)
            messages.info(request, f"{lote.cultura} ({lote.codigo}) removido do carrinho.")
            continue
        valor = request.POST.get(f"qtd_{lote.pk}")
        if valor is None:
            continue
        try:
            qtd = Decimal(valor.replace(",", "."))
        except InvalidOperation:
            messages.error(request, f"Quantidade inválida para {lote.codigo}.")
            continue
        if qtd <= 0:
            carrinho.remover(lote.pk)
        elif qtd < 1:
            messages.error(request, f"A quantidade mínima é 1 kg ({lote.codigo}).")
        elif qtd > lote.quantidade_disponivel_kg:
            messages.error(request, f"Só há {kg(lote.quantidade_disponivel_kg)} disponíveis em {lote.codigo}.")
        else:
            carrinho.definir(lote.pk, qtd)
    return redirect("carrinho")


def gerar_codigo_pedido():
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
    if any(i["problema"] for i in itens):
        messages.error(request, "Ajuste os itens com problema antes de finalizar.")
        return redirect("carrinho")
    grupos = carrinho.por_produtor(itens)

    if request.method == "POST":
        form = FinalizarPedidoForm(request.POST)
        if form.is_valid():
            try:
                pedidos = criar_pedidos(comprador, grupos, form.cleaned_data)
            except ValidationError as erro:
                for msg in erro.messages:
                    messages.error(request, msg)
                return redirect("carrinho")
            carrinho.limpar()
            for pedido in pedidos:
                if not notificacoes.novo_pedido(request, pedido):
                    messages.warning(request, f"Pedido {pedido.codigo} registrado, mas não foi possível "
                                              "avisar o produtor por e-mail.")
            codigos = ", ".join(p.codigo for p in pedidos)
            messages.success(request, f"Pedido{'s' if len(pedidos) > 1 else ''} {codigos} enviado"
                                      f"{'s' if len(pedidos) > 1 else ''} ao produtor. Aguarde a confirmação.")
            return redirect("meus_pedidos")
        messages.error(request, "Não foi possível finalizar. Corrija os erros abaixo.")
    else:
        form = FinalizarPedidoForm(initial={
            "endereco_entrega": f"{comprador.endereco}, {comprador.municipio}-{comprador.uf}",
            "data_entrega_prevista": timezone.localdate() + timedelta(days=3),
        })
    return render(request, "pedidos/finalizar.html", {
        "form": form, "grupos": grupos, "total": sum((g["total"] for g in grupos), Decimal("0")),
    })


@transaction.atomic
def criar_pedidos(comprador, grupos, dados):
    """Cria um pedido por produtor e baixa o estoque dos lotes. Tudo ou nada:
    se algum lote não tiver mais a quantidade, nenhum pedido é criado."""
    pedidos = []
    for grupo in grupos:
        pedido = Pedido(
            codigo=gerar_codigo_pedido(), comprador=comprador, produtor=grupo["produtor"],
            forma_pagamento=dados["forma_pagamento"], endereco_entrega=dados["endereco_entrega"],
            data_entrega_prevista=dados["data_entrega_prevista"], observacoes=dados["observacoes"],
        )
        pedido.full_clean()
        pedido.save()
        for item in grupo["itens"]:
            # relê o lote com trava para evitar vender a mesma fruta duas vezes
            lote = Lote.objects.select_for_update().get(pk=item["lote"].pk)
            novo = ItemPedido(pedido=pedido, lote=lote, quantidade_kg=item["quantidade"],
                              preco_unitario=lote.preco_kg)
            try:
                novo.full_clean()
            except ValidationError as erro:
                raise ValidationError(
                    [f"{lote.codigo}: {m}" for m in erro.messages]) from erro
            novo.save()
            lote.quantidade_disponivel_kg -= item["quantidade"]
            if lote.quantidade_disponivel_kg <= 0:
                lote.status = Lote.Status.ESGOTADO
            lote.save(update_fields=["quantidade_disponivel_kg", "status"])
        pedidos.append(pedido)
    return pedidos


def devolver_estoque(pedido):
    """Pedido cancelado: a quantidade volta para os lotes."""
    for item in pedido.itens.select_related("lote"):
        lote = Lote.objects.select_for_update().get(pk=item.lote_id)
        lote.quantidade_disponivel_kg = min(lote.quantidade_kg,
                                            lote.quantidade_disponivel_kg + item.quantidade_kg)
        if lote.status == Lote.Status.ESGOTADO and lote.quantidade_disponivel_kg > 0:
            lote.status = Lote.Status.DISPONIVEL
        lote.save(update_fields=["quantidade_disponivel_kg", "status"])


# --------------------------------------------------------------------------- #
# Listas e detalhe de pedidos
# --------------------------------------------------------------------------- #

def _lista(request, pedidos, template, extra):
    status = request.GET.get("status", "")
    contagem = dict(pedidos.order_by().values_list("status").annotate(n=Count("id")))
    if status in Pedido.Status.values:
        pedidos = pedidos.filter(status=status)
    pedidos = pedidos.com_totais().annotate(total_com_frete=ExpressionWrapper(
        Coalesce(F("total_anotado"), Value(Decimal("0"))) + F("valor_frete"),
        output_field=DecimalField(max_digits=14, decimal_places=2)))
    pagina = Paginator(pedidos.order_by("-data_pedido", "-pk"),
                       PEDIDOS_POR_PAGINA).get_page(request.GET.get("pagina"))
    abas = [{"valor": v, "rotulo": r, "total": contagem.get(v, 0)} for v, r in Pedido.Status.choices]
    return render(request, template, {
        "pagina": pagina, "status": status, "abas": abas, "total_geral": sum(contagem.values()),
        "parametros": f"status={status}" if status else "", **extra,
    })


@login_required
def meus_pedidos(request):
    comprador = comprador_de(request.user)
    if comprador is None:
        messages.error(request, "Esta página é só para compradores.")
        return redirect("inicio" if produtor_de(request.user) else "catalogo")
    pedidos = comprador.pedidos.select_related("produtor")
    return _lista(request, pedidos, "pedidos/meus_pedidos.html", {"comprador": comprador})


@login_required
def pedidos_recebidos(request):
    produtor = produtor_de(request.user)
    if produtor is None:
        messages.error(request, "Esta página é só para produtores.")
        return redirect("inicio")
    pedidos = produtor.pedidos_recebidos.select_related("comprador")
    return _lista(request, pedidos, "pedidos/pedidos_recebidos.html", {"produtor": produtor})


def _pedido_do_usuario(request, codigo):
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


@login_required
def detalhe_pedido(request, codigo):
    pedido, eh_comprador, eh_produtor = _pedido_do_usuario(request, codigo)
    itens = pedido.itens.select_related("lote__cultura", "lote__propriedade")
    avaliacao = Avaliacao.objects.filter(pedido=pedido).first()
    acoes = []
    if eh_produtor:
        acoes = [(acao, rotulo) for acao, (_, rotulo) in ACOES_PRODUTOR.get(pedido.status, {}).items()]
    return render(request, "pedidos/detalhe_pedido.html", {
        "pedido": pedido, "itens": itens, "avaliacao": avaliacao,
        "eh_comprador": eh_comprador, "eh_produtor": eh_produtor, "acoes": acoes,
        "pode_cancelar": eh_comprador and pedido.status == Pedido.Status.PENDENTE,
        "pode_avaliar": eh_comprador and pedido.status == Pedido.Status.ENTREGUE and avaliacao is None,
    })


@login_required
@require_POST
def mudar_status(request, codigo):
    pedido, eh_comprador, eh_produtor = _pedido_do_usuario(request, codigo)
    acao = request.POST.get("acao")
    if eh_produtor and acao in ACOES_PRODUTOR.get(pedido.status, {}):
        novo_status = ACOES_PRODUTOR[pedido.status][acao][0]
    elif eh_comprador and acao == "cancelar" and pedido.status == Pedido.Status.PENDENTE:
        novo_status = Pedido.Status.CANCELADO
    else:
        messages.error(request, "Esta ação não é permitida para o pedido no status atual.")
        return redirect("detalhe_pedido", codigo=codigo)

    with transaction.atomic():
        if novo_status == Pedido.Status.CANCELADO:
            devolver_estoque(pedido)
        pedido.status = novo_status
        if novo_status == Pedido.Status.ENTREGUE:
            pedido.data_entrega = timezone.localdate()
        pedido.save(update_fields=["status", "data_entrega"])

    messages.success(request, f"Pedido {pedido.codigo}: {pedido.get_status_display().lower()}.")
    if eh_produtor and not notificacoes.status_alterado(request, pedido):
        messages.warning(request, "Não foi possível avisar o comprador por e-mail.")
    return redirect("detalhe_pedido", codigo=codigo)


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

    form = AvaliacaoForm(request.POST or None)
    form.instance.pedido = pedido
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, f"Obrigado! Sua avaliação de {pedido.produtor} foi registrada.")
            return redirect("detalhe_pedido", codigo=codigo)
        messages.error(request, "Não foi possível salvar a avaliação. Corrija os erros abaixo.")
    return render(request, "pedidos/avaliar.html", {"form": form, "pedido": pedido})
