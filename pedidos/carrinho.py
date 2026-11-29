"""Carrinho de compras guardado na sessão do Django.

Funciona para visitantes anônimos (a sessão é criada pelo SessionMiddleware
com um cookie), então o comprador pode montar o pedido antes de entrar ou
criar a conta. No login o Django troca a chave da sessão, mas mantém os dados,
então o carrinho continua lá depois de entrar.

Formato na sessão:  {"<id do lote>": "<quantidade em kg>"}
"""

from collections import OrderedDict
from decimal import Decimal, InvalidOperation

from produtores.models import Lote, lotes_a_venda
from produtores.perfis import kg

CHAVE_SESSAO = "carrinho"
QTD_MINIMA = Decimal("1")


class Carrinho:
    def __init__(self, request):
        self.sessao = request.session
        self.dados = self.sessao.get(CHAVE_SESSAO, {})

    # ------------------------------------------------------------------ #
    # alteração
    # ------------------------------------------------------------------ #
    def _salvar(self):
        self.sessao[CHAVE_SESSAO] = self.dados
        self.sessao.modified = True

    def quantidade_de(self, lote_id):
        try:
            return Decimal(self.dados.get(str(lote_id), "0"))
        except InvalidOperation:
            return Decimal("0")

    def definir(self, lote_id, quantidade):
        if quantidade <= 0:
            self.remover(lote_id)
            return
        self.dados[str(lote_id)] = str(quantidade)
        self._salvar()

    def remover(self, lote_id):
        if self.dados.pop(str(lote_id), None) is not None:
            self._salvar()

    def limpar(self):
        self.dados = {}
        self._salvar()

    # ------------------------------------------------------------------ #
    # leitura
    # ------------------------------------------------------------------ #
    def __len__(self):
        return len(self.dados)

    def itens(self):
        """Itens do carrinho com o lote atualizado do banco e eventuais problemas
        (lote esgotado/vencido ou quantidade acima do estoque atual)."""
        ids = [int(i) for i in self.dados]
        lotes = Lote.objects.filter(pk__in=ids).select_related(
            "cultura", "propriedade", "propriedade__produtor")
        a_venda = set(lotes_a_venda().filter(pk__in=ids).values_list("pk", flat=True))
        itens = []
        for lote in lotes:
            qtd = self.quantidade_de(lote.pk)
            problema = ""
            if lote.pk not in a_venda:
                problema = "Este lote não está mais à venda."
            elif qtd > lote.quantidade_disponivel_kg:
                problema = f"Só há {kg(lote.quantidade_disponivel_kg)} disponíveis."
            itens.append({"lote": lote, "quantidade": qtd, "subtotal": qtd * lote.preco_kg,
                          "problema": problema})
        # ids que sumiram do banco saem do carrinho
        for sumido in set(ids) - {l.pk for l in lotes}:
            self.remover(sumido)
        return sorted(itens, key=lambda i: (i["lote"].propriedade.produtor.nome, i["lote"].codigo))

    def por_produtor(self, itens=None):
        """Agrupa os itens por produtor: cada produtor vira um pedido separado."""
        grupos = OrderedDict()
        for item in itens if itens is not None else self.itens():
            produtor = item["lote"].propriedade.produtor
            grupo = grupos.setdefault(produtor.pk, {"produtor": produtor, "itens": [], "total": Decimal("0")})
            grupo["itens"].append(item)
            grupo["total"] += item["subtotal"]
        return list(grupos.values())
