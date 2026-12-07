"""Views do app produtores: catálogo público, detalhe do lote, cadastro de
produtor e a área do produtor (lotes e propriedades)."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render

from pedidos.cotacoes import cotacoes_atuais
from pedidos.models import Avaliacao

from .contas import cadastrar_conta
from .forms import FiltroCatalogoForm, LoteForm, ProdutorForm, PropriedadeForm
from .models import Lote, Propriedade, lotes_a_venda
from .perfis import PRODUTOR, comprador_de, perfil_obrigatorio, produtor_de
from .utils import dados_enviados, salvar_com_codigo_unico

LOTES_POR_PAGINA = 10
CATALOGO_POR_PAGINA = 12
ULTIMAS_AVALIACOES = 3

ORDEM_PADRAO = ["-data_colheita", "codigo"]
ORDENACOES = {
    "menor_preco": ["preco_kg", "codigo"],
    "maior_preco": ["-preco_kg", "codigo"],
    "maior_qtd": ["-quantidade_disponivel_kg", "codigo"],
}


def gerar_codigo_lote(data_colheita):
    """Código de rastreio do lote: VF + ano da colheita + sequência (VF26-00001)."""
    prefixo = f"VF{data_colheita:%y}-"
    seq = Lote.objects.filter(codigo__startswith=prefixo).count() + 1
    while Lote.objects.filter(codigo=f"{prefixo}{seq:05d}").exists():
        seq += 1
    return f"{prefixo}{seq:05d}"


# --------------------------------------------------------------------------- #
# Páginas públicas
# --------------------------------------------------------------------------- #

def _filtrar_catalogo(lotes, filtro):
    """Aplica a busca, os filtros e a ordenação escolhidos no formulário."""
    if not filtro.is_valid():
        return lotes.order_by(*ORDEM_PADRAO)

    f = filtro.cleaned_data
    if f["q"]:
        termo = f["q"].strip()
        lotes = lotes.filter(
            Q(cultura__variedade__icontains=termo) | Q(cultura__fruta__icontains=termo)
            | Q(propriedade__produtor__nome__icontains=termo) | Q(codigo__icontains=termo)
        )
    filtros_exatos = {
        "cultura__fruta": f["fruta"],
        "propriedade__municipio": f["cidade"],
        "propriedade__uf": f["uf"],
        "destino": f["destino"],
    }
    lotes = lotes.filter(**{campo: valor for campo, valor in filtros_exatos.items() if valor})
    if f["preco_min"] is not None:
        lotes = lotes.filter(preco_kg__gte=f["preco_min"])
    if f["preco_max"] is not None:
        lotes = lotes.filter(preco_kg__lte=f["preco_max"])
    return lotes.order_by(*ORDENACOES.get(f["ordenar"], ORDEM_PADRAO))


def catalogo(request):
    base = lotes_a_venda().select_related("cultura", "propriedade", "propriedade__produtor")
    cidades = sorted(set(base.values_list("propriedade__municipio", flat=True)))
    filtro = FiltroCatalogoForm(request.GET or None, cidades=cidades)

    lotes = _filtrar_catalogo(base, filtro)
    pagina = Paginator(lotes, CATALOGO_POR_PAGINA).get_page(request.GET.get("pagina"))

    # mantém os filtros nos links de paginação
    parametros = request.GET.copy()
    parametros.pop("pagina", None)
    return render(request, "produtores/catalogo.html", {
        "filtro": filtro, "pagina": pagina, "parametros": parametros.urlencode(),
        "cotacoes": cotacoes_atuais(),
    })


def detalhe_lote(request, pk):
    lote = get_object_or_404(
        Lote.objects.select_related("cultura", "propriedade", "propriedade__produtor"), pk=pk)
    produtor = lote.propriedade.produtor
    avaliacoes = Avaliacao.objects.filter(pedido__produtor=produtor)
    return render(request, "produtores/detalhe_lote.html", {
        "lote": lote,
        "produtor": produtor,
        "a_venda": lotes_a_venda().filter(pk=lote.pk).exists(),
        "reputacao": avaliacoes.aggregate(media=Avg("nota"), total=Count("id")),
        "avaliacoes": avaliacoes.select_related("pedido__comprador")[:ULTIMAS_AVALIACOES],
        "certificacoes": lote.propriedade.certificacoes.all(),
        "cotacoes": cotacoes_atuais(),
    })


def inicio(request):
    """Destino depois do login: cada perfil vai para a sua área."""
    if produtor_de(request.user):
        return redirect("lista_lotes")
    if comprador_de(request.user):
        return redirect("meus_pedidos")
    if request.user.is_staff:
        return redirect("admin:index")
    return redirect("catalogo")


# --------------------------------------------------------------------------- #
# Cadastro de conta
# --------------------------------------------------------------------------- #

def escolher_cadastro(request):
    return render(request, "contas/escolher_cadastro.html", {"next": request.GET.get("next", "")})


def cadastro_produtor(request):
    def ao_concluir(produtor):
        messages.success(request, f"Bem-vindo(a), {produtor.nome}! Agora cadastre sua primeira propriedade.")
        return redirect("nova_propriedade")

    return cadastrar_conta(request, ProdutorForm, "Cadastro de produtor", ao_concluir)


# --------------------------------------------------------------------------- #
# Área do produtor
# --------------------------------------------------------------------------- #

@perfil_obrigatorio(PRODUTOR)
def lista_lotes(request, produtor):
    lotes = (Lote.objects.filter(propriedade__produtor=produtor)
             .select_related("propriedade", "cultura")
             .order_by("-criado_em", "-pk"))
    pagina = Paginator(lotes, LOTES_POR_PAGINA).get_page(request.GET.get("pagina"))
    return render(request, "produtores/lista_lotes.html", {"produtor": produtor, "pagina": pagina})


@perfil_obrigatorio(PRODUTOR)
def novo_lote(request, produtor):
    if not produtor.propriedades.exists():
        messages.info(request, "Antes de publicar um lote, cadastre uma propriedade.")
        return redirect("nova_propriedade")

    form = LoteForm(dados_enviados(request), produtor=produtor)
    if request.method == "POST":
        if form.is_valid():
            lote = form.save(commit=False)
            salvar_com_codigo_unico(lote, lambda: gerar_codigo_lote(lote.data_colheita))
            messages.success(request, f"Lote {lote.codigo} cadastrado com sucesso!")
            return redirect("lista_lotes")
        messages.error(request, "Não foi possível cadastrar o lote. Corrija os erros abaixo.")
    return render(request, "produtores/novo_lote.html", {"form": form})


@perfil_obrigatorio(PRODUTOR)
def lista_propriedades(request, produtor):
    propriedades = (produtor.propriedades.prefetch_related("culturas", "certificacoes")
                    .annotate(total_lotes=Count("lotes")))
    return render(request, "produtores/lista_propriedades.html", {"propriedades": propriedades})


@perfil_obrigatorio(PRODUTOR)
def editar_propriedade(request, produtor, pk=None):
    """Cadastra uma propriedade nova (sem pk) ou edita uma do próprio produtor."""
    propriedade = get_object_or_404(Propriedade, pk=pk, produtor=produtor) if pk else None

    form = PropriedadeForm(dados_enviados(request), instance=propriedade, produtor=produtor)
    if request.method == "POST":
        if form.is_valid():
            salva = form.save()
            acao = "atualizada" if propriedade else "cadastrada"
            messages.success(request, f"Propriedade {salva.nome} {acao} com sucesso!")
            return redirect("lista_propriedades")
        messages.error(request, "Não foi possível salvar a propriedade. Corrija os erros abaixo.")
    return render(request, "produtores/form_propriedade.html", {"form": form, "propriedade": propriedade})
