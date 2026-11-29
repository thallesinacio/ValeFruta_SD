from django import forms

from .models import Cultura, Lote


class LoteForm(forms.ModelForm):
    class Meta:
        model = Lote
        fields = [
            "propriedade", "cultura", "classificacao", "destino",
            "quantidade_kg", "quantidade_disponivel_kg", "preco_kg",
            "data_colheita", "validade_dias", "observacoes",
        ]
        widgets = {
            "data_colheita": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "observacoes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, produtor=None, **kwargs):
        super().__init__(*args, **kwargs)
        # o produtor só pode escolher as propriedades dele e as culturas que
        # elas cultivam (o clean() do Lote ainda confere a combinação exata)
        if produtor is not None:
            self.fields["propriedade"].queryset = produtor.propriedades.all()
            self.fields["cultura"].queryset = (
                Cultura.objects.filter(propriedades__produtor=produtor).distinct()
            )
