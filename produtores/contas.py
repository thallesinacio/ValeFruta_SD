"""Cadastro de conta, igual para produtores e compradores: a mesma tela junta
o formulário da conta (usuário, e-mail e senha) e o do perfil."""

from django.contrib import messages
from django.contrib.auth import login
from django.db import transaction
from django.shortcuts import render

from .forms import UsuarioForm
from .utils import dados_enviados

TEMPLATE_CADASTRO = "contas/cadastro.html"


def cadastrar_conta(request, perfil_form_class, titulo, ao_concluir):
    """Mostra e processa a tela de cadastro.

    O usuário e o perfil são gravados na mesma transação: se um falhar, o
    outro não fica salvo pela metade. Depois o usuário já entra logado e
    ``ao_concluir(perfil)`` decide a mensagem e o redirecionamento."""
    dados = dados_enviados(request)
    usuario_form = UsuarioForm(dados, prefix="conta")
    perfil_form = perfil_form_class(dados, prefix="perfil")

    if dados is not None:
        if usuario_form.is_valid() and perfil_form.is_valid():
            with transaction.atomic():
                usuario = usuario_form.save()
                perfil = perfil_form.save(commit=False)
                perfil.usuario = usuario
                perfil.save()
            login(request, usuario, backend="django.contrib.auth.backends.ModelBackend")
            return ao_concluir(perfil)
        messages.error(request, "Não foi possível criar a conta. Corrija os erros abaixo.")

    return render(request, TEMPLATE_CADASTRO, {
        "titulo": titulo,
        "usuario_form": usuario_form,
        "perfil_form": perfil_form,
        "next": request.GET.get("next", ""),
    })
