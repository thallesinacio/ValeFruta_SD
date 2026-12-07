from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User

from .models import UF_CHOICES, Cultura, Lote, Produtor, Propriedade


# --------------------------------------------------------------------------- #
# Cadastro de usuário (usado por produtores e por compradores)
# --------------------------------------------------------------------------- #

class UsuarioForm(UserCreationForm):
    """Login, e-mail e senha da conta. O e-mail é obrigatório porque é usado
    na recuperação de senha e nas notificações de pedidos."""

    email = forms.EmailField(label="E-mail", help_text="Usado para recuperar a senha e receber avisos.")

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Já existe uma conta com este e-mail.")
        return email


def so_digitos(texto):
    return "".join(c for c in (texto or "") if c.isdigit())


def formatar_documento(texto):
    """Aceita CPF/CNPJ com ou sem pontuação e devolve com a máscara.
    Se não tiver 11 nem 14 dígitos, devolve como veio (a validação acusa o erro)."""
    d = so_digitos(texto)
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return (texto or "").strip()


def formatar_telefone(texto):
    """Aceita o telefone com ou sem pontuação (e com ou sem +55) e devolve
    no formato (87) 99999-9999 ou (87) 3333-4444."""
    d = so_digitos(texto)
    if len(d) in (12, 13) and d.startswith("55"):
        d = d[2:]
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return (texto or "").strip()


class DocumentoTelefoneMixin:
    """Formata CPF/CNPJ e telefone antes da validação do model, para o usuário
    poder digitar só os números. Os dígitos verificadores continuam sendo
    conferidos pelo model (validar_documento)."""

    def clean_documento(self):
        documento = formatar_documento(self.cleaned_data.get("documento"))
        tipo = self.data.get(self.add_prefix("tipo_pessoa"))
        digitos = len(so_digitos(documento))
        if tipo == "PF" and digitos == 14:
            raise forms.ValidationError("Isto parece um CNPJ. Para CNPJ, escolha 'Pessoa jurídica'.")
        if tipo == "PJ" and digitos == 11:
            raise forms.ValidationError("Isto parece um CPF. Para CPF, escolha 'Pessoa física'.")
        return documento

    def clean_telefone(self):
        return formatar_telefone(self.cleaned_data.get("telefone"))


DICAS_CADASTRO = {
    "documento": "Pode digitar só os números.",
    "telefone": "Com DDD. Pode digitar só os números.",
}


class ProdutorForm(DocumentoTelefoneMixin, forms.ModelForm):
    class Meta:
        model = Produtor
        fields = ["nome", "tipo_pessoa", "documento", "telefone", "municipio", "uf", "bio"]
        widgets = {
            "documento": forms.TextInput(attrs={"placeholder": "CPF ou CNPJ", "inputmode": "numeric"}),
            "telefone": forms.TextInput(attrs={"placeholder": "87 99999-9999", "inputmode": "tel"}),
            "bio": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = DICAS_CADASTRO


# --------------------------------------------------------------------------- #
# Propriedade e lote
# --------------------------------------------------------------------------- #

class PropriedadeForm(forms.ModelForm):
    class Meta:
        model = Propriedade
        fields = [
            "nome", "municipio", "uf", "perimetro_irrigado", "area_hectares",
            "tipo_irrigacao", "latitude", "longitude", "culturas", "certificacoes",
        ]
        widgets = {
            "culturas": forms.CheckboxSelectMultiple,
            "certificacoes": forms.CheckboxSelectMultiple,
            "latitude": forms.NumberInput(attrs={"step": "0.000001", "placeholder": "-9.398"}),
            "longitude": forms.NumberInput(attrs={"step": "0.000001", "placeholder": "-40.500"}),
        }
        help_texts = {
            "latitude": "Entre -12 e -7 (região do Vale). Petrolina fica em torno de -9,39.",
            "longitude": "Entre -43 e -38. Petrolina fica em torno de -40,50.",
        }

    def __init__(self, *args, produtor, **kwargs):
        super().__init__(*args, **kwargs)
        self.produtor = produtor
        self.instance.produtor = produtor

    def clean_nome(self):
        # o produtor não faz parte do formulário, então a restrição
        # "nome único por produtor" precisa ser conferida aqui
        nome = self.cleaned_data["nome"]
        repetidas = self.produtor.propriedades.filter(nome__iexact=nome).exclude(pk=self.instance.pk)
        if repetidas.exists():
            raise forms.ValidationError("Você já tem uma propriedade com este nome.")
        return nome


class PrecoField(forms.DecimalField):
    """Preço em reais que aceita vírgula ou ponto: "30", "29,90", "29.90", "1.234,56".

    É um campo de texto (com teclado numérico no celular) e não um
    <input type="number">: no campo numérico, rolar a roda do mouse sobre ele
    muda o valor sem o usuário perceber (R$ 30,00 virava R$ 29,98), e ele
    também não aceita a vírgula, que é o padrão brasileiro."""

    widget = forms.TextInput

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.widget.attrs.update({"inputmode": "decimal", "placeholder": "ex.: 3,50", "autocomplete": "off"})

    def to_python(self, value):
        if isinstance(value, str) and "," in value:
            # com vírgula, o ponto só pode ser separador de milhar: "1.234,56" -> "1234.56"
            value = value.replace(".", "").replace(",", ".")
        return super().to_python(value)


class LoteForm(forms.ModelForm):
    class Meta:
        model = Lote
        fields = [
            "propriedade", "cultura", "classificacao", "destino",
            "quantidade_kg", "quantidade_disponivel_kg", "preco_kg",
            "data_colheita", "validade_dias", "observacoes",
        ]
        field_classes = {"preco_kg": PrecoField}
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


# --------------------------------------------------------------------------- #
# Filtros do catálogo público
# --------------------------------------------------------------------------- #

class FiltroCatalogoForm(forms.Form):
    ORDENACAO = [
        ("recentes", "Colheita mais recente"),
        ("menor_preco", "Menor preço"),
        ("maior_preco", "Maior preço"),
        ("maior_qtd", "Maior quantidade"),
    ]

    q = forms.CharField(label="Buscar", required=False,
                        widget=forms.TextInput(attrs={"placeholder": "fruta, variedade ou produtor"}))
    fruta = forms.ChoiceField(label="Fruta", required=False,
                              choices=[("", "Todas")] + list(Cultura.Fruta.choices))
    cidade = forms.ChoiceField(label="Cidade", required=False)
    uf = forms.ChoiceField(label="UF", required=False, choices=[("", "Todas")] + UF_CHOICES)
    preco_min = forms.DecimalField(label="Preço mín. (R$/kg)", required=False, min_value=0,
                                   decimal_places=2)
    preco_max = forms.DecimalField(label="Preço máx. (R$/kg)", required=False, min_value=0,
                                   decimal_places=2)
    destino = forms.ChoiceField(label="Destino", required=False,
                                choices=[("", "Todos")] + list(Lote.Destino.choices))
    ordenar = forms.ChoiceField(label="Ordenar por", required=False, choices=ORDENACAO)

    def __init__(self, *args, cidades=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cidade"].choices = [("", "Todas")] + [(c, c) for c in cidades]

    def clean(self):
        dados = super().clean()
        minimo, maximo = dados.get("preco_min"), dados.get("preco_max")
        if minimo is not None and maximo is not None and minimo > maximo:
            self.add_error("preco_max", "O preço máximo deve ser maior que o mínimo.")
        return dados
