from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from pedidos.cotacoes import cotacoes_atuais

from .forms import FiltroCatalogoForm, LoteForm, ProdutorForm, PropriedadeForm, UsuarioForm
from .models import Lote, Propriedade, lotes_a_venda
from .perfis import comprador_de, produtor_de

LOTES_POR_PAGINA = 10
CATALOGO_POR_PAGINA = 12


def produtor_logado(request):
    return produtor_de(request.user)


def gerar_codigo_lote(data_colheita):
    prefixo = f"VF{data_colheita:%y}-"
    seq = Lote.objects.filter(codigo__startswith=prefixo).count() + 1
    while Lote.objects.filter(codigo=f"{prefixo}{seq:05d}").exists():
        seq += 1
    return f"{prefixo}{seq:05d}"


def proxima_url(request, padrao):
    """Para onde ir depois do cadastro: o ?next= (se for do próprio site) ou o padrão."""
    destino = request.POST.get("next") or request.GET.get("next")
    if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}):
        return destino
    return padrao


# --------------------------------------------------------------------------- #
# Páginas públicas
# --------------------------------------------------------------------------- #

def catalogo(request):
    base = lotes_a_venda().select_related("cultura", "propriedade", "propriedade__produtor")
    cidades = sorted(set(base.values_list("propriedade__municipio", flat=True)))
    filtro = FiltroCatalogoForm(request.GET or None, cidades=cidades)

    lotes = base
    if filtro.is_valid():
        f = filtro.cleaned_data
        if f["q"]:
            termo = f["q"].strip()
            lotes = lotes.filter(
                Q(cultura__variedade__icontains=termo) | Q(cultura__fruta__icontains=termo)
                | Q(propriedade__produtor__nome__icontains=termo) | Q(codigo__icontains=termo)
            )
        if f["fruta"]:
            lotes = lotes.filter(cultura__fruta=f["fruta"])
        if f["cidade"]:
            lotes = lotes.filter(propriedade__municipio=f["cidade"])
        if f["uf"]:
            lotes = lotes.filter(propriedade__uf=f["uf"])
        if f["preco_min"] is not None:
            lotes = lotes.filter(preco_kg__gte=f["preco_min"])
        if f["preco_max"] is not None:
            lotes = lotes.filter(preco_kg__lte=f["preco_max"])
        if f["destino"]:
            lotes = lotes.filter(destino=f["destino"])
        ordem = {
            "menor_preco": ["preco_kg", "codigo"],
            "maior_preco": ["-preco_kg", "codigo"],
            "maior_qtd": ["-quantidade_disponivel_kg", "codigo"],
        }.get(f["ordenar"], ["-data_colheita", "codigo"])
        lotes = lotes.order_by(*ordem)
    else:
        lotes = lotes.order_by("-data_colheita", "codigo")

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
    a_venda = lotes_a_venda().filter(pk=lote.pk).exists()
    from pedidos.models import Avaliacao
    reputacao = Avaliacao.objects.filter(pedido__produtor=produtor).aggregate(
        media=Avg("nota"), total=Count("id"))
    ultimas = (Avaliacao.objects.filter(pedido__produtor=produtor)
               .select_related("pedido__comprador")[:3])
    return render(request, "produtores/detalhe_lote.html", {
        "lote": lote, "produtor": produtor, "a_venda": a_venda,
        "reputacao": reputacao, "avaliacoes": ultimas,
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
    if request.method == "POST":
        usuario_form = UsuarioForm(request.POST, prefix="conta")
        perfil_form = ProdutorForm(request.POST, prefix="perfil")
        if usuario_form.is_valid() and perfil_form.is_valid():
            with transaction.atomic():
                usuario = usuario_form.save()
                produtor = perfil_form.save(commit=False)
                produtor.usuario = usuario
                produtor.save()
            login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, f"Bem-vindo(a), {produtor.nome}! Agora cadastre sua primeira propriedade.")
            return redirect("nova_propriedade")
        messages.error(request, "Não foi possível criar a conta. Corrija os erros abaixo.")
    else:
        usuario_form = UsuarioForm(prefix="conta")
        perfil_form = ProdutorForm(prefix="perfil")
    return render(request, "contas/cadastro.html", {
        "titulo": "Cadastro de produtor", "usuario_form": usuario_form, "perfil_form": perfil_form,
    })


# --------------------------------------------------------------------------- #
# Área do produtor
# --------------------------------------------------------------------------- #

def exige_produtor(request):
    produtor = produtor_logado(request)
    if produtor is None:
        messages.error(request, "Esta página é só para produtores.")
    return produtor


@login_required
def lista_lotes(request):
    produtor = exige_produtor(request)
    if produtor is None:
        return redirect("inicio" if comprador_de(request.user) else "login")

    lotes = (Lote.objects.filter(propriedade__produtor=produtor)
             .select_related("propriedade", "cultura")
             .order_by("-criado_em", "-pk"))
    pagina = Paginator(lotes, LOTES_POR_PAGINA).get_page(request.GET.get("pagina"))
    return render(request, "produtores/lista_lotes.html", {"produtor": produtor, "pagina": pagina})


@login_required
def novo_lote(request):
    produtor = exige_produtor(request)
    if produtor is None:
        return redirect("inicio" if comprador_de(request.user) else "login")
    if not produtor.propriedades.exists():
        messages.info(request, "Antes de publicar um lote, cadastre uma propriedade.")
        return redirect("nova_propriedade")

    if request.method == "POST":
        form = LoteForm(request.POST, produtor=produtor)
        if form.is_valid():
            lote = form.save(commit=False)
            lote.codigo = gerar_codigo_lote(lote.data_colheita)
            lote.save()
            messages.success(request, f"Lote {lote.codigo} cadastrado com sucesso!")
            return redirect("lista_lotes")
        messages.error(request, "Não foi possível cadastrar o lote. Corrija os erros abaixo.")
    else:
        form = LoteForm(produtor=produtor)

    return render(request, "produtores/novo_lote.html", {"form": form})


@login_required
def lista_propriedades(request):
    produtor = exige_produtor(request)
    if produtor is None:
        return redirect("inicio")
    propriedades = (produtor.propriedades.prefetch_related("culturas", "certificacoes")
                    .annotate(total_lotes=Count("lotes")))
    return render(request, "produtores/lista_propriedades.html", {"propriedades": propriedades})


@login_required
def editar_propriedade(request, pk=None):
    produtor = exige_produtor(request)
    if produtor is None:
        return redirect("inicio")
    propriedade = get_object_or_404(Propriedade, pk=pk, produtor=produtor) if pk else None

    if request.method == "POST":
        form = PropriedadeForm(request.POST, instance=propriedade, produtor=produtor)
        if form.is_valid():
            salva = form.save()
            acao = "atualizada" if propriedade else "cadastrada"
            messages.success(request, f"Propriedade {salva.nome} {acao} com sucesso!")
            return redirect("lista_propriedades")
        messages.error(request, "Não foi possível salvar a propriedade. Corrija os erros abaixo.")
    else:
        form = PropriedadeForm(instance=propriedade, produtor=produtor)
    return render(request, "produtores/form_propriedade.html", {"form": form, "propriedade": propriedade})
