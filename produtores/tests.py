"""Testes dos requisitos obrigatórios: validação de CPF/CNPJ, filtro de culturas
no formulário de lote, paginação, humanização e recuperação de senha.

Rodar com:  python manage.py test
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .forms import LoteForm
from .models import Cultura, Lote, Produtor, Propriedade, cnpj_valido, cpf_valido


class ValidacaoDocumentoTests(TestCase):
    def test_cpf(self):
        self.assertTrue(cpf_valido("529.982.247-25"))
        self.assertFalse(cpf_valido("529.982.247-24"))   # dígito errado
        self.assertFalse(cpf_valido("111.111.111-11"))   # todos iguais
        self.assertFalse(cpf_valido("123"))

    def test_cnpj(self):
        self.assertTrue(cnpj_valido("11.222.333/0001-81"))
        self.assertFalse(cnpj_valido("11.222.333/0001-80"))
        self.assertFalse(cnpj_valido("00.000.000/0000-00"))

    def test_produtor_com_cpf_invalido_e_rejeitado(self):
        usuario = User.objects.create_user("x", password="senha-forte-123")
        produtor = Produtor(usuario=usuario, nome="X", tipo_pessoa="PF",
                            documento="529.982.247-24", telefone="(87) 99999-9999",
                            municipio="Petrolina", uf="PE")
        with self.assertRaises(ValidationError) as ctx:
            produtor.full_clean()
        self.assertIn("documento", ctx.exception.message_dict)


class BaseProdutorTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = User.objects.create_user(
            "produtor", email="produtor@exemplo.com", password="senha-forte-123")
        cls.produtor = Produtor.objects.create(
            usuario=cls.usuario, nome="Produtor Teste", tipo_pessoa="PF",
            documento="529.982.247-25", telefone="(87) 99999-9999",
            municipio="Petrolina", uf="PE")
        cls.manga = Cultura.objects.create(fruta="manga", variedade="Tommy Atkins", ciclo_dias=120)
        cls.uva = Cultura.objects.create(fruta="uva", variedade="Arra 15", ciclo_dias=120)
        cls.melancia = Cultura.objects.create(fruta="melancia", variedade="Crimson Sweet", ciclo_dias=90)
        cls.propriedade = Propriedade.objects.create(
            produtor=cls.produtor, nome="Sítio", municipio="Petrolina", uf="PE",
            area_hectares=Decimal("10"), latitude=Decimal("-9.4"), longitude=Decimal("-40.5"))
        cls.propriedade.culturas.add(cls.manga, cls.uva)


class LoteFormTests(BaseProdutorTestCase):
    def test_lista_so_culturas_do_produtor(self):
        form = LoteForm(produtor=self.produtor)
        self.assertEqual(list(form.fields["cultura"].queryset.order_by("fruta")),
                         [self.manga, self.uva])

    def test_cultura_de_fora_e_rejeitada(self):
        form = LoteForm(produtor=self.produtor, data={
            "propriedade": self.propriedade.pk, "cultura": self.melancia.pk,
            "classificacao": "cat1", "destino": "interno",
            "quantidade_kg": "500", "quantidade_disponivel_kg": "400", "preco_kg": "3.50",
            "data_colheita": timezone.localdate().isoformat(), "validade_dias": "15",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("cultura", form.errors)

    def test_preco_aceita_virgula_e_ponto(self):
        dados = {
            "propriedade": self.propriedade.pk, "cultura": self.uva.pk,
            "classificacao": "cat1", "destino": "interno",
            "quantidade_kg": "500", "quantidade_disponivel_kg": "400",
            "data_colheita": timezone.localdate().isoformat(), "validade_dias": "15",
        }
        for digitado, esperado in [("30", "30"), ("30,00", "30"), ("29,9", "29.90"), ("29.90", "29.90")]:
            with self.subTest(digitado=digitado):
                form = LoteForm(produtor=self.produtor, data={**dados, "preco_kg": digitado})
                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["preco_kg"], Decimal(esperado))
        # o campo é de texto: a roda do mouse não altera o valor
        self.assertEqual(LoteForm(produtor=self.produtor).fields["preco_kg"].widget.input_type, "text")


class ListaLotesTests(BaseProdutorTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        hoje = timezone.localdate()
        for i in range(23):
            Lote.objects.create(
                codigo=f"VF26-{i:05d}", propriedade=cls.propriedade, cultura=cls.manga,
                quantidade_kg=Decimal("2500"), quantidade_disponivel_kg=Decimal("1500"),
                preco_kg=Decimal("3.50"), data_colheita=hoje - timedelta(days=i))

    def setUp(self):
        self.client.force_login(self.usuario)

    def test_paginacao(self):
        resposta = self.client.get(reverse("lista_lotes"))
        self.assertEqual(len(resposta.context["pagina"]), 10)
        self.assertContains(resposta, "Página 1 de 3")
        resposta = self.client.get(reverse("lista_lotes"), {"pagina": 3})
        self.assertEqual(len(resposta.context["pagina"]), 3)
        # página inválida cai na última/primeira em vez de dar erro
        self.assertEqual(self.client.get(reverse("lista_lotes"), {"pagina": "abc"}).status_code, 200)

    def test_humanizacao(self):
        # a última página tem os lotes criados primeiro (colhidos hoje e ontem)
        resposta = self.client.get(reverse("lista_lotes"), {"pagina": 3})
        self.assertContains(resposta, "1.500")      # intcomma com separador pt-BR
        self.assertContains(resposta, "R$ 3,50")    # vírgula decimal
        self.assertContains(resposta, "hoje")       # naturalday
        self.assertContains(resposta, "ontem")
        self.assertContains(resposta, "agora")      # tempo_atras

    def test_tempo_atras(self):
        from .templatetags.valefruta_extras import tempo_atras
        agora = timezone.now()
        self.assertEqual(tempo_atras(agora), "agora")
        self.assertEqual(tempo_atras(agora - timedelta(minutes=5)), "há 5\xa0minutos")
        self.assertEqual(tempo_atras(agora - timedelta(days=3)), "há 3\xa0dias")
        self.assertEqual(tempo_atras(agora - timedelta(days=80)), "há 2\xa0meses")


class RecuperacaoSenhaTests(BaseProdutorTestCase):
    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_fluxo_completo(self):
        login = self.client.get(reverse("login"))
        self.assertContains(login, reverse("password_reset"))

        resposta = self.client.post(reverse("password_reset"), {"email": "produtor@exemplo.com"})
        self.assertRedirects(resposta, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("redefinição de senha", mail.outbox[0].subject)

        link = next(linha for linha in mail.outbox[0].body.splitlines() if "/senha/redefinir/" in linha)
        caminho = link.split("testserver", 1)[1]
        resposta = self.client.get(caminho, follow=True)  # troca o token pela sessão
        self.assertTrue(resposta.context["validlink"])

        resposta = self.client.post(resposta.redirect_chain[-1][0], {
            "new_password1": "NovaSenha!2026", "new_password2": "NovaSenha!2026"})
        self.assertRedirects(resposta, reverse("password_reset_complete"))
        self.assertTrue(self.client.login(username="produtor", password="NovaSenha!2026"))

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_email_desconhecido_nao_envia(self):
        self.client.post(reverse("password_reset"), {"email": "ninguem@exemplo.com"})
        self.assertEqual(len(mail.outbox), 0)
