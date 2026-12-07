from datetime import timedelta
from decimal import Decimal

from django import forms
from django.utils import timezone

from produtores.forms import DICAS_CADASTRO, DocumentoTelefoneMixin
from produtores.perfis import kg

from .carrinho import QTD_MINIMA
from .models import Avaliacao, Comprador, Pedido

PRAZO_MAXIMO_ENTREGA_DIAS = 60


class CompradorForm(DocumentoTelefoneMixin, forms.ModelForm):
    class Meta:
        model = Comprador
        fields = ["nome", "tipo", "tipo_pessoa", "documento", "telefone", "endereco", "municipio", "uf"]
        widgets = {
            "documento": forms.TextInput(attrs={"placeholder": "CPF ou CNPJ", "inputmode": "numeric"}),
            "telefone": forms.TextInput(attrs={"placeholder": "87 99999-9999", "inputmode": "tel"}),
        }
        help_texts = DICAS_CADASTRO


class AdicionarCarrinhoForm(forms.Form):
    quantidade = forms.DecimalField(label="Quantidade (kg)", min_value=QTD_MINIMA,
                                    max_digits=10, decimal_places=2)

    def __init__(self, *args, lote, ja_no_carrinho=Decimal("0"), **kwargs):
        super().__init__(*args, **kwargs)
        self.lote = lote
        self.ja_no_carrinho = ja_no_carrinho
        self.fields["quantidade"].widget.attrs.update(
            {"max": lote.quantidade_disponivel_kg, "step": "1"})

    def clean_quantidade(self):
        qtd = self.cleaned_data["quantidade"]
        disponivel = self.lote.quantidade_disponivel_kg
        if qtd + self.ja_no_carrinho > disponivel:
            if self.ja_no_carrinho:
                raise forms.ValidationError(
                    f"Você já tem {kg(self.ja_no_carrinho)} deste lote no carrinho e só há "
                    f"{kg(disponivel)} disponíveis.")
            raise forms.ValidationError(f"Só há {kg(disponivel)} disponíveis neste lote.")
        return qtd


class FinalizarPedidoForm(forms.Form):
    endereco_entrega = forms.CharField(label="Endereço de entrega", max_length=200)
    data_entrega_prevista = forms.DateField(
        label="Entrega desejada", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    forma_pagamento = forms.ChoiceField(label="Forma de pagamento", choices=Pedido.Pagamento.choices)
    observacoes = forms.CharField(label="Observações para o produtor", required=False,
                                  widget=forms.Textarea(attrs={"rows": 3}))

    def clean_data_entrega_prevista(self):
        data = self.cleaned_data["data_entrega_prevista"]
        hoje = timezone.localdate()
        if data < hoje:
            raise forms.ValidationError("A data de entrega não pode estar no passado.")
        if data > hoje + timedelta(days=PRAZO_MAXIMO_ENTREGA_DIAS):
            raise forms.ValidationError(f"Escolha uma data nos próximos {PRAZO_MAXIMO_ENTREGA_DIAS} dias.")
        return data


class AvaliacaoForm(forms.ModelForm):
    ESTRELAS = [(n, "★" * n + "☆" * (5 - n)) for n in range(5, 0, -1)]

    nota = forms.TypedChoiceField(label="Nota geral", choices=ESTRELAS, coerce=int,
                                  widget=forms.RadioSelect)
    qualidade_fruta = forms.TypedChoiceField(label="Qualidade da fruta", choices=ESTRELAS, coerce=int,
                                             widget=forms.RadioSelect)
    pontualidade = forms.TypedChoiceField(label="Pontualidade da entrega", choices=ESTRELAS, coerce=int,
                                          widget=forms.RadioSelect)

    class Meta:
        model = Avaliacao
        fields = ["nota", "qualidade_fruta", "pontualidade", "comentario"]
        widgets = {"comentario": forms.Textarea(attrs={"rows": 3})}
