"""Busca a cotação do dólar e do euro na AwesomeAPI e grava no banco.

    python manage.py atualizar_cotacoes

O catálogo já busca sozinho quando não há cotação do dia; este comando serve
para forçar a atualização ou para ser agendado (ex.: tarefa diária no servidor).
"""

from django.core.management.base import BaseCommand, CommandError
from django.utils.formats import number_format

from pedidos.cotacoes import ErroCotacao, atualizar_cotacoes


class Command(BaseCommand):
    help = "Atualiza as cotações de USD e EUR a partir da AwesomeAPI."

    def handle(self, *args, **opcoes):
        try:
            cotacoes = atualizar_cotacoes()
        except ErroCotacao as erro:
            raise CommandError(str(erro))
        for c in cotacoes:
            self.stdout.write(self.style.SUCCESS(
                f"{c.moeda} {c.data:%d/%m/%Y}: compra R$ {number_format(c.compra, 4)}, "
                f"venda R$ {number_format(c.venda, 4)}"))
