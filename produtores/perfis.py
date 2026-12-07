"""Perfis de usuário: descobre se quem está logado é produtor, comprador ou
nenhum dos dois, e protege as páginas que são só de um perfil."""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.humanize.templatetags.humanize import intcomma
from django.shortcuts import redirect
from django.template.defaultfilters import floatformat

PRODUTOR = "produtor"
COMPRADOR = "comprador"


def produtor_de(usuario):
    """Produtor ligado ao usuário, ou None.

    Se o usuário não tem perfil de produtor, o acesso a ``usuario.produtor``
    levanta um erro que também é um AttributeError, por isso o getattr basta
    (e cobre o visitante anônimo)."""
    return getattr(usuario, PRODUTOR, None)


def comprador_de(usuario):
    """Comprador ligado ao usuário, ou None (mesma ideia de produtor_de)."""
    return getattr(usuario, COMPRADOR, None)


_BUSCAR_PERFIL = {PRODUTOR: produtor_de, COMPRADOR: comprador_de}
_SO_PARA = {
    PRODUTOR: "Esta página é só para produtores.",
    COMPRADOR: "Esta página é só para compradores.",
}


def perfil_obrigatorio(perfil):
    """Decorador de view: exige login e o perfil indicado ("produtor" ou
    "comprador"). A view recebe o perfil já carregado logo depois do request:

        @perfil_obrigatorio(PRODUTOR)
        def lista_lotes(request, produtor): ...

    Quem não tem o perfil recebe uma mensagem e vai para a própria área
    (a view "inicio" sabe para onde mandar cada um)."""
    buscar = _BUSCAR_PERFIL[perfil]

    def decorador(view):
        @login_required
        @wraps(view)
        def view_protegida(request, *args, **kwargs):
            dono = buscar(request.user)
            if dono is None:
                messages.error(request, _SO_PARA[perfil])
                return redirect("inicio")
            return view(request, dono, *args, **kwargs)

        return view_protegida

    return decorador


def kg(valor):
    """Quantidade formatada para mensagens: 2460.00 -> "2.460 kg"."""
    return f"{intcomma(floatformat(valor, -2))} kg"
