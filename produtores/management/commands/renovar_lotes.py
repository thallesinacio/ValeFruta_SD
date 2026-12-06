"""Traz os lotes disponíveis dos dados fictícios para perto da data de hoje.

Os dados do popular_banco são gerados com data de referência fixa
(30/09/2026). Com o passar do tempo, os lotes disponíveis vencem
(colheita + validade < hoje) e o catálogo público fica vazio. Este comando
avança a data de colheita (e de publicação) desses lotes, mantendo a
distância entre eles.

    python manage.py renovar_lotes            # usa a data de hoje
    python manage.py renovar_lotes --dry-run  # só mostra o que faria
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from produtores.models import Lote, lotes_a_venda


class Command(BaseCommand):
    help = "Avança as datas dos lotes disponíveis para que voltem a aparecer no catálogo."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Não grava nada.")

    def handle(self, *args, **opcoes):
        hoje = timezone.localdate()
        # só os lotes disponíveis que já venceram; os cadastrados de verdade
        # (ainda na validade) ficam como estão
        disponiveis = Lote.objects.filter(status=Lote.Status.DISPONIVEL, quantidade_disponivel_kg__gt=0)
        vencidos = [l.pk for l in disponiveis if l.valido_ate < hoje]
        lotes = Lote.objects.filter(pk__in=vencidos)
        mais_recente = lotes.aggregate(m=Max("data_colheita"))["m"]
        antes = lotes_a_venda().count()
        if mais_recente is None:
            self.stdout.write(f"Nenhum lote vencido para renovar ({antes} lotes no catálogo).")
            return

        # o lote vencido colhido mais recentemente passa a ter sido colhido hoje
        dias = (hoje - mais_recente).days

        self.stdout.write(f"Avançando {lotes.count()} lotes em {dias} dias...")
        if opcoes["dry_run"]:
            return
        delta = timedelta(days=dias)
        with transaction.atomic():
            for lote in lotes:
                lote.data_colheita += delta
                lote.criado_em = min(lote.criado_em + delta, timezone.now())
                lote.save(update_fields=["data_colheita", "criado_em"])
        self.stdout.write(self.style.SUCCESS(
            f"Pronto: o catálogo passou de {antes} para {lotes_a_venda().count()} lotes."))
