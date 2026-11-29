from produtores.perfis import comprador_de, produtor_de

from .carrinho import CHAVE_SESSAO


def perfil_e_carrinho(request):
    """Disponibiliza em todos os templates o perfil do usuário logado
    ("produtor", "comprador" ou None) e quantos itens há no carrinho."""
    if not hasattr(request, "user"):
        return {}
    perfil = None
    if produtor_de(request.user):
        perfil = "produtor"
    elif comprador_de(request.user):
        perfil = "comprador"
    return {"perfil": perfil, "itens_carrinho": len(request.session.get(CHAVE_SESSAO, {}))}
