"""Testes do lado do comprador: catálogo, cadastro, carrinho anônimo, pedidos,
status, e-mails e avaliação.  Rodar com:  python manage.py test
"""

import json
from datetime import timedelta
from decimal import Decimal
from unittest import mock
from urllib.error import URLError

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from produtores.models import Cultura, Lote, Produtor, Propriedade

from . import cotacoes
from .models import Avaliacao, Comprador, CotacaoCambio, Pedido
from .views import baixar_estoque

SENHA = "Fruta!Boa2026"


def criar_produtor(username, documento, municipio="Petrolina"):
    usuario = User.objects.create_user(username, email=f"{username}@ex.com", password=SENHA)
    produtor = Produtor.objects.create(usuario=usuario, nome=username.title(), tipo_pessoa="PF",
                                       documento=documento, telefone="(87) 99999-9999",
                                       municipio=municipio, uf="PE")
    prop = Propriedade.objects.create(produtor=produtor, nome="Sítio", municipio=municipio, uf="PE",
                                      area_hectares=Decimal("10"), latitude=Decimal("-9.4"),
                                      longitude=Decimal("-40.5"))
    return produtor, prop


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   COTACAO_BUSCA_AUTOMATICA=False)
class FluxoCompraTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manga = Cultura.objects.create(fruta="manga", variedade="Palmer", ciclo_dias=120)
        cls.uva = Cultura.objects.create(fruta="uva", variedade="Itália", ciclo_dias=120)
        cls.produtor_a, prop_a = criar_produtor("produtor_a", "529.982.247-25")
        cls.produtor_b, prop_b = criar_produtor("produtor_b", "155.812.657-04", "Juazeiro")
        prop_a.culturas.add(cls.manga)
        prop_b.culturas.add(cls.uva)
        hoje = timezone.localdate()

        def lote(codigo, prop, cultura, preco, colheita=hoje, **extra):
            return Lote.objects.create(codigo=codigo, propriedade=prop, cultura=cultura,
                                       quantidade_kg=Decimal("1000"), quantidade_disponivel_kg=Decimal("500"),
                                       preco_kg=Decimal(preco), data_colheita=colheita, **extra)

        cls.lote_manga = lote("VF26-00001", prop_a, cls.manga, "3.00")
        cls.lote_uva = lote("VF26-00002", prop_b, cls.uva, "8.00")
        cls.lote_vencido = lote("VF26-00003", prop_a, cls.manga, "2.00", colheita=hoje - timedelta(days=60))
        cls.lote_esgotado = lote("VF26-00004", prop_a, cls.manga, "2.50", status="esgotado")

        usuario = User.objects.create_user("comprador", email="comprador@ex.com", password=SENHA)
        cls.comprador = Comprador.objects.create(
            usuario=usuario, nome="Mercado Teste", tipo="mercado", tipo_pessoa="PJ",
            documento="11.222.333/0001-81", telefone="(87) 3333-4444", endereco="Rua A, 1",
            municipio="Petrolina", uf="PE")

    # ------------------------------------------------------------------ #
    def adicionar(self, lote, qtd):
        return self.client.post(reverse("adicionar_ao_carrinho", args=[lote.pk]), {"quantidade": qtd})

    def finalizar(self, **extra):
        dados = {"endereco_entrega": "Rua A, 1", "forma_pagamento": "pix", "observacoes": "",
                 "data_entrega_prevista": (timezone.localdate() + timedelta(days=2)).isoformat()}
        dados.update(extra)
        return self.client.post(reverse("finalizar_pedido"), dados)

    # ------------------------------------------------------------------ #
    def test_catalogo_mostra_so_lotes_a_venda(self):
        resposta = self.client.get(reverse("catalogo"))
        lotes = list(resposta.context["pagina"])
        self.assertIn(self.lote_manga, lotes)
        self.assertNotIn(self.lote_vencido, lotes)
        self.assertNotIn(self.lote_esgotado, lotes)

    def test_filtros_do_catalogo(self):
        url = reverse("catalogo")
        self.assertEqual(list(self.client.get(url, {"fruta": "uva"}).context["pagina"]), [self.lote_uva])
        self.assertEqual(list(self.client.get(url, {"cidade": "Juazeiro"}).context["pagina"]), [self.lote_uva])
        self.assertEqual(list(self.client.get(url, {"preco_max": "5"}).context["pagina"]), [self.lote_manga])
        self.assertEqual(list(self.client.get(url, {"q": "palmer"}).context["pagina"]), [self.lote_manga])
        ordem = list(self.client.get(url, {"ordenar": "maior_preco"}).context["pagina"])
        self.assertEqual(ordem, [self.lote_uva, self.lote_manga])

    def test_carrinho_anonimo_sobrevive_ao_login(self):
        self.adicionar(self.lote_manga, "100")
        self.adicionar(self.lote_uva, "50")
        resposta = self.client.get(reverse("finalizar_pedido"))
        self.assertRedirects(resposta, f"{reverse('login')}?next={reverse('finalizar_pedido')}")
        self.client.post(reverse("login"), {"username": "comprador", "password": SENHA})
        self.assertEqual(len(self.client.get(reverse("carrinho")).context["grupos"]), 2)

    def test_nao_adiciona_mais_que_o_disponivel(self):
        self.adicionar(self.lote_manga, "400")
        self.adicionar(self.lote_manga, "200")  # 600 > 500
        self.assertEqual(self.client.session["carrinho"], {str(self.lote_manga.pk): "400"})
        self.assertEqual(self.adicionar(self.lote_vencido, "10").status_code, 404)

    def test_finalizar_cria_um_pedido_por_produtor_e_baixa_estoque(self):
        self.client.force_login(self.comprador.usuario)
        self.adicionar(self.lote_manga, "500")
        self.adicionar(self.lote_uva, "50")
        resposta = self.finalizar()
        self.assertRedirects(resposta, reverse("meus_pedidos"))

        pedidos = Pedido.objects.filter(comprador=self.comprador)
        self.assertEqual(pedidos.count(), 2)
        self.assertEqual({p.produtor for p in pedidos}, {self.produtor_a, self.produtor_b})
        self.assertTrue(all(p.status == "pendente" for p in pedidos))

        self.lote_manga.refresh_from_db()
        self.lote_uva.refresh_from_db()
        self.assertEqual(self.lote_manga.quantidade_disponivel_kg, 0)
        self.assertEqual(self.lote_manga.status, "esgotado")
        self.assertEqual(self.lote_uva.quantidade_disponivel_kg, Decimal("450"))
        self.assertEqual(self.client.session["carrinho"], {})

        # cada produtor recebeu um e-mail
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["produtor_a@ex.com", "produtor_b@ex.com"])

    def test_finalizar_falha_se_estoque_acabou_no_meio_tempo(self):
        self.client.force_login(self.comprador.usuario)
        self.adicionar(self.lote_manga, "300")
        Lote.objects.filter(pk=self.lote_manga.pk).update(quantidade_disponivel_kg=Decimal("100"))
        resposta = self.finalizar()
        self.assertRedirects(resposta, reverse("carrinho"))
        self.assertFalse(Pedido.objects.exists())

    def test_data_de_entrega_no_passado_e_recusada(self):
        self.client.force_login(self.comprador.usuario)
        self.adicionar(self.lote_manga, "10")
        resposta = self.finalizar(data_entrega_prevista="2000-01-01")
        self.assertEqual(resposta.status_code, 200)
        self.assertIn("data_entrega_prevista", resposta.context["form"].errors)

    def test_produtor_nao_compra(self):
        self.client.force_login(self.produtor_a.usuario)
        self.adicionar(self.lote_uva, "10")
        self.assertNotIn("carrinho", self.client.session)

    def fazer_pedido(self):
        self.client.force_login(self.comprador.usuario)
        self.adicionar(self.lote_manga, "100")
        self.finalizar()
        mail.outbox.clear()
        return Pedido.objects.get()

    def test_fluxo_de_status_e_avaliacao(self):
        pedido = self.fazer_pedido()
        url_status = reverse("mudar_status", args=[pedido.codigo])

        # comprador não pode aceitar o próprio pedido
        self.client.post(url_status, {"acao": "aceitar"})
        pedido.refresh_from_db()
        self.assertEqual(pedido.status, "pendente")

        produtor = self.client_class()
        produtor.force_login(self.produtor_a.usuario)
        for acao, esperado in [("aceitar", "aceito"), ("enviar", "em_transporte"), ("entregar", "entregue")]:
            produtor.post(url_status, {"acao": acao})
            pedido.refresh_from_db()
            self.assertEqual(pedido.status, esperado)
        self.assertEqual(pedido.data_entrega, timezone.localdate())
        self.assertEqual(len(mail.outbox), 3)  # comprador avisado a cada mudança
        self.assertEqual(mail.outbox[-1].to, ["comprador@ex.com"])

        # outro produtor nem vê o pedido
        intruso = self.client_class()
        intruso.force_login(self.produtor_b.usuario)
        self.assertEqual(intruso.get(reverse("detalhe_pedido", args=[pedido.codigo])).status_code, 403)

        url_avaliar = reverse("avaliar_pedido", args=[pedido.codigo])
        self.client.post(url_avaliar, {"nota": 5, "qualidade_fruta": 4, "pontualidade": 5, "comentario": "Ótimo"})
        self.assertEqual(Avaliacao.objects.get().nota, 5)
        self.client.post(url_avaliar, {"nota": 1, "qualidade_fruta": 1, "pontualidade": 1})
        self.assertEqual(Avaliacao.objects.count(), 1)

        resposta = self.client.get(reverse("detalhe_lote", args=[self.lote_uva.pk]))
        self.assertEqual(resposta.context["reputacao"]["total"], 0)  # avaliação é do produtor A
        resposta = self.client.get(reverse("detalhe_lote", args=[self.lote_manga.pk]))
        self.assertEqual(resposta.context["reputacao"]["total"], 1)

    def test_nao_avalia_pedido_nao_entregue(self):
        pedido = self.fazer_pedido()
        self.client.post(reverse("avaliar_pedido", args=[pedido.codigo]),
                         {"nota": 5, "qualidade_fruta": 5, "pontualidade": 5})
        self.assertFalse(Avaliacao.objects.exists())

    def test_cancelar_devolve_estoque(self):
        pedido = self.fazer_pedido()
        self.lote_manga.refresh_from_db()
        self.assertEqual(self.lote_manga.quantidade_disponivel_kg, Decimal("400"))
        self.client.post(reverse("mudar_status", args=[pedido.codigo]), {"acao": "cancelar"})
        pedido.refresh_from_db()
        self.lote_manga.refresh_from_db()
        self.assertEqual(pedido.status, "cancelado")
        self.assertEqual(self.lote_manga.quantidade_disponivel_kg, Decimal("500"))

    # ------------------------------------------------------------------ #
    # Concorrência: regras garantidas pelo banco
    # ------------------------------------------------------------------ #
    def test_cancelar_duas_vezes_nao_devolve_em_dobro(self):
        pedido = self.fazer_pedido()
        url = reverse("mudar_status", args=[pedido.codigo])
        self.client.post(url, {"acao": "cancelar"})
        self.client.post(url, {"acao": "cancelar"})  # segundo clique
        self.lote_manga.refresh_from_db()
        self.assertEqual(self.lote_manga.quantidade_disponivel_kg, Decimal("500"))

    def test_banco_recusa_estoque_invalido(self):
        lote = Lote.objects.filter(pk=self.lote_manga.pk)
        with self.assertRaises(IntegrityError), transaction.atomic():
            lote.update(quantidade_disponivel_kg=Decimal("-1"))
        with self.assertRaises(IntegrityError), transaction.atomic():
            lote.update(quantidade_disponivel_kg=Decimal("1001"))  # colhido = 1000

    def test_baixa_de_estoque_nao_vende_mais_que_o_disponivel(self):
        with self.assertRaises(ValidationError):
            baixar_estoque(self.lote_manga, Decimal("501"))
        self.lote_manga.refresh_from_db()
        self.assertEqual(self.lote_manga.quantidade_disponivel_kg, Decimal("500"))

    def test_codigo_de_pedido_repetido_tenta_o_proximo(self):
        primeiro = self.fazer_pedido()
        # simula a corrida: o gerador devolve um código que outro pedido acabou de usar
        with mock.patch("pedidos.views.gerar_codigo_pedido",
                        side_effect=[primeiro.codigo, "PD9912-99999"]):
            self.adicionar(self.lote_manga, "10")
            self.finalizar()
        self.assertEqual(Pedido.objects.count(), 2)
        self.assertTrue(Pedido.objects.filter(codigo="PD9912-99999").exists())

    def test_lista_de_pedidos_filtra_por_status(self):
        pedido = self.fazer_pedido()
        url = reverse("meus_pedidos")
        self.assertEqual(list(self.client.get(url).context["pagina"]), [pedido])
        self.assertEqual(list(self.client.get(url, {"status": "entregue"}).context["pagina"]), [])
        produtor = self.client_class()
        produtor.force_login(self.produtor_a.usuario)
        self.assertEqual(list(produtor.get(reverse("pedidos_recebidos")).context["pagina"]), [pedido])


@override_settings(COTACAO_BUSCA_AUTOMATICA=False)
class CadastroTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manga = Cultura.objects.create(fruta="manga", variedade="Palmer", ciclo_dias=120)

    def dados_conta(self, **extra):
        dados = {"conta-username": "novo", "conta-email": "novo@ex.com",
                 "conta-password1": SENHA, "conta-password2": SENHA}
        dados.update(extra)
        return dados

    def test_cadastro_comprador_volta_para_o_next(self):
        dados = self.dados_conta(**{
            "next": reverse("finalizar_pedido"), "perfil-nome": "Bar do Zé", "perfil-tipo": "restaurante",
            "perfil-tipo_pessoa": "PF", "perfil-documento": "529.982.247-25",
            "perfil-telefone": "(87) 99999-0000", "perfil-endereco": "Rua B, 2",
            "perfil-municipio": "Petrolina", "perfil-uf": "PE"})
        resposta = self.client.post(reverse("cadastro_comprador"), dados)
        self.assertRedirects(resposta, reverse("finalizar_pedido"), fetch_redirect_response=False)
        self.assertEqual(Comprador.objects.get().usuario.email, "novo@ex.com")

    def test_cadastro_com_documento_invalido_nao_cria_usuario(self):
        dados = self.dados_conta(**{
            "perfil-nome": "Bar do Zé", "perfil-tipo": "restaurante", "perfil-tipo_pessoa": "PF",
            "perfil-documento": "529.982.247-24", "perfil-telefone": "(87) 99999-0000",
            "perfil-endereco": "Rua B, 2", "perfil-municipio": "Petrolina", "perfil-uf": "PE"})
        resposta = self.client.post(reverse("cadastro_comprador"), dados)
        self.assertEqual(resposta.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_cadastro_produtor_e_propriedade(self):
        dados = self.dados_conta(**{
            "perfil-nome": "Zé da Manga", "perfil-tipo_pessoa": "PF", "perfil-documento": "529.982.247-25",
            "perfil-telefone": "(87) 99999-0000", "perfil-municipio": "Petrolina", "perfil-uf": "PE"})
        resposta = self.client.post(reverse("cadastro_produtor"), dados)
        self.assertRedirects(resposta, reverse("nova_propriedade"))

        propriedade = {"nome": "Sítio Novo", "municipio": "Petrolina", "uf": "PE", "area_hectares": "5",
                       "tipo_irrigacao": "gotejamento", "latitude": "-9.39", "longitude": "-40.5",
                       "culturas": [self.manga.pk]}
        resposta = self.client.post(reverse("nova_propriedade"), propriedade)
        self.assertRedirects(resposta, reverse("lista_propriedades"))
        prop = Propriedade.objects.get()
        self.assertEqual(prop.produtor.nome, "Zé da Manga")
        self.assertEqual(list(prop.culturas.all()), [self.manga])

        # nome repetido para o mesmo produtor
        resposta = self.client.post(reverse("nova_propriedade"), propriedade)
        self.assertIn("nome", resposta.context["form"].errors)

        # editar
        resposta = self.client.post(reverse("editar_propriedade", args=[prop.pk]),
                                    {**propriedade, "area_hectares": "8"})
        prop.refresh_from_db()
        self.assertEqual(prop.area_hectares, Decimal("8"))

    def test_aceita_documento_e_telefone_sem_mascara_e_senha_simples(self):
        dados = self.dados_conta(**{
            "conta-password1": "12345678", "conta-password2": "12345678",
            "perfil-nome": "Bar do Zé", "perfil-tipo": "restaurante", "perfil-tipo_pessoa": "PF",
            "perfil-documento": "52998224725", "perfil-telefone": "87999990000",
            "perfil-endereco": "Rua B, 2", "perfil-municipio": "Petrolina", "perfil-uf": "PE"})
        self.client.post(reverse("cadastro_comprador"), dados)
        comprador = Comprador.objects.get()
        self.assertEqual(comprador.documento, "529.982.247-25")
        self.assertEqual(comprador.telefone, "(87) 99999-0000")

    def test_cnpj_com_pessoa_fisica_tem_mensagem_clara(self):
        dados = self.dados_conta(**{
            "perfil-nome": "Zé", "perfil-tipo_pessoa": "PF", "perfil-documento": "11222333000181",
            "perfil-telefone": "8733334444", "perfil-municipio": "Petrolina", "perfil-uf": "PE"})
        resposta = self.client.post(reverse("cadastro_produtor"), dados)
        self.assertIn("parece um CNPJ", str(resposta.context["perfil_form"].errors["documento"]))
        self.assertFalse(User.objects.exists())

    def test_email_repetido(self):
        User.objects.create_user("outro", email="novo@ex.com", password=SENHA)
        resposta = self.client.post(reverse("cadastro_produtor"), self.dados_conta())
        self.assertIn("email", resposta.context["usuario_form"].errors)


# --------------------------------------------------------------------------- #
# API externa de cotação (a resposta da AwesomeAPI é simulada)
# --------------------------------------------------------------------------- #

RESPOSTA_API = {
    "USDBRL": {"code": "USD", "codein": "BRL", "bid": "5.2279", "ask": "5.2285",
               "create_date": "2026-12-05 11:55:53"},
    "EURBRL": {"code": "EUR", "codein": "BRL", "bid": "5.8462", "ask": "5.8497",
               "create_date": "2026-12-05 11:55:56"},
}


def resposta_falsa(dados):
    """Imita o objeto devolvido por urlopen (usado com 'with')."""
    resposta = mock.MagicMock()
    resposta.read.return_value = json.dumps(dados).encode("utf-8")
    resposta.__enter__.return_value = resposta
    return resposta


class CotacaoTests(TestCase):
    def setUp(self):
        cache.clear()

    @mock.patch("pedidos.cotacoes.urlopen")
    def test_atualizar_grava_compra_e_venda(self, urlopen):
        urlopen.return_value = resposta_falsa(RESPOSTA_API)
        cotacoes.atualizar_cotacoes()
        usd = CotacaoCambio.objects.get(moeda="USD")
        self.assertEqual((usd.compra, usd.venda), (Decimal("5.2279"), Decimal("5.2285")))
        self.assertEqual(str(usd.data), "2026-12-05")
        self.assertEqual(usd.fonte, "AwesomeAPI")
        # rodar de novo no mesmo dia atualiza em vez de duplicar
        cotacoes.atualizar_cotacoes()
        self.assertEqual(CotacaoCambio.objects.count(), 2)

    @mock.patch("pedidos.cotacoes.urlopen", side_effect=URLError("sem rede"))
    def test_api_fora_do_ar_usa_ultima_cotacao(self, urlopen):
        CotacaoCambio.objects.create(moeda="USD", data="2026-09-30", compra=Decimal("5.10"),
                                     venda=Decimal("5.11"))
        with self.assertRaises(cotacoes.ErroCotacao):
            cotacoes.atualizar_cotacoes()
        atuais = cotacoes.cotacoes_atuais()
        self.assertEqual(atuais["USD"].venda, Decimal("5.11"))
        self.assertTrue(atuais["falhou"])

    @mock.patch("pedidos.cotacoes.urlopen")
    def test_resposta_inesperada(self, urlopen):
        urlopen.return_value = resposta_falsa({"USDBRL": {"bid": "abc"}})
        with self.assertRaises(cotacoes.ErroCotacao):
            cotacoes.atualizar_cotacoes()
        self.assertFalse(CotacaoCambio.objects.exists())

    @mock.patch("pedidos.cotacoes.urlopen")
    def test_tenta_no_maximo_uma_vez_a_cada_10_minutos(self, urlopen):
        urlopen.side_effect = URLError("sem rede")
        cotacoes.cotacoes_atuais()
        cotacoes.cotacoes_atuais()
        self.assertEqual(urlopen.call_count, 1)

    @mock.patch("pedidos.cotacoes.urlopen")
    def test_fim_de_semana_nao_e_falha(self, urlopen):
        # sábado: a API responde com a cotação de sexta; não é erro
        urlopen.return_value = resposta_falsa(RESPOSTA_API)
        atuais = cotacoes.cotacoes_atuais()
        self.assertFalse(atuais["falhou"])
        self.assertEqual(str(atuais["USD"].data), "2026-12-05")
        cotacoes.cotacoes_atuais()
        self.assertEqual(urlopen.call_count, 1)  # não consulta de novo antes de 10 minutos

    def test_conversao_para_dolar(self):
        from produtores.templatetags.valefruta_extras import em_moeda
        usd = CotacaoCambio(moeda="USD", venda=Decimal("5.00"), compra=Decimal("4.99"))
        self.assertEqual(em_moeda(Decimal("3.50"), usd), Decimal("0.70"))
        self.assertEqual(em_moeda(Decimal("3.50"), None), "")
