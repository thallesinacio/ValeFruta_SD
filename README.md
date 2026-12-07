# ValeFruta

Vitrine digital que conecta produtores de frutas do Vale do São Francisco
(Petrolina-PE, Juazeiro-BA e região) a compradores: feirantes, mercados,
restaurantes, distribuidores, indústrias de polpa e exportadores.

Projeto da disciplina **Sistemas Distribuídos (CCMP0054) – UNIVASF**, em Python + Django.

---

## Como rodar no seu computador (desenvolvimento)

Requer **Python 3.10 ou superior**. Sem nenhuma variável de ambiente, o projeto
usa o `db.sqlite3` que já vem populado e roda com `DEBUG` ligado.

```
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python manage.py renovar_lotes  # traz os lotes fictícios para a data de hoje
python manage.py runserver
```

Acesse http://localhost:8000/. No ambiente de desenvolvimento o admin é
`admin` / `admin123`; **no servidor essa senha não vale** (veja abaixo).

> A VM Vagrant das primeiras entregas (Python 3.8 + Django 3.2) não é mais
> suportada: a entrega final usa Django 5.2, PostgreSQL e Docker.
>
> Antes de zipar uma entrega, apague a pasta `.venv`: ela tem centenas de MB e
> não faz parte do projeto.

---

## Como rodar com Docker (igual ao servidor)

O `docker-compose.yml` segue o padrão da disciplina: containers `web`
(Django + gunicorn), `postgres`, `pgadmin`, `proxy` (nginx) e `ssl`
(certificados Let's Encrypt).

1. Copie `.env.example` para `.env.prod` e troque **todas** as senhas.
   O `.env.prod` não vai para o Git.
2. Copie `.env.dominio.example` para `.env` e coloque o domínio
   (`DOMINIO=valefruta.com.br`). O compose monta sozinho `www.`, `api.` e `adm.`.
3. Suba tudo:

```
docker compose up -d --build
docker ps                 # web, postgres, pgadmin, proxy e ssl
docker logs -f web        # migração e carga inicial
```

Para testar no próprio computador, sem domínio e sem HTTPS, use o arquivo
`docker-compose.local.yml`, que publica o Django em http://localhost:8001:

```
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build postgres web
```

### Processo de migração e carga inicial

O `entrypoint.sh` roda toda vez que o container `web` sobe:

1. `migrate`: cria e atualiza as tabelas no PostgreSQL;
2. `collectstatic`: junta o CSS e o JS do admin para o whitenoise;
3. `loaddata carga_inicial.json`: só se o banco estiver vazio (primeira vez);
4. `definir_admin`: define a senha do admin a partir de `DJANGO_ADMIN_PASSWORD`;
5. `renovar_lotes`: traz os lotes fictícios para a data de hoje;
6. `gunicorn`: servidor de produção.

O `carga_inicial.json` é uma cópia dos dados do `db.sqlite3`. Os e-mails dos
usuários fictícios usam `example.com`, um domínio reservado: com o SMTP real
ligado, nenhum aviso de pedido chega a uma pessoa de verdade. Para gerar de novo:

```
python -X utf8 manage.py dumpdata --natural-foreign --natural-primary -e contenttypes -e auth.permission -e admin.logentry -e sessions --indent 1 -o carga_inicial.json
```

### E-mail de verdade (Gmail)

Preencha `EMAIL_HOST_USER` e `EMAIL_HOST_PASSWORD` no `.env.prod` com uma conta
Gmail e uma [senha de app](https://myaccount.google.com/apppasswords) (exige
verificação em duas etapas). Para testar o envio:

```
docker exec -it web python manage.py sendtestemail seu-email@gmail.com
```

### Atualizar o servidor depois de mudar o código

```
git pull
docker compose up -d --build web
```

---

## Recriar os dados fictícios

Para apagar e gerar os dados de novo:

```bash
python manage.py popular_banco --limpar
```

O comando usa Faker `pt_BR` com semente fixa, então sempre gera os mesmos dados.
Ele também recria o superusuário `admin`, com a senha de `DJANGO_ADMIN_PASSWORD`
(ou `admin123`, se a variável não existir). Os 550 usuários fictícios
(produtores e compradores) usam a senha `senha123`, mas não têm acesso ao admin.

Para recriar o banco do zero:

```bash
rm db.sqlite3                      # no Windows: del db.sqlite3
python manage.py migrate
python manage.py popular_banco
```

---

## Problemas comuns

| Sintoma | Causa | Solução |
|---|---|---|
| Catálogo vazio | Lotes fictícios vencidos | `python manage.py renovar_lotes` |
| Admin sem CSS no servidor | `collectstatic` não rodou | `docker logs web` e confira o `entrypoint.sh` |
| `CSRF verification failed` no servidor | Domínio fora de `DJANGO_CSRF_TRUSTED_ORIGINS` | Inclua `https://seu-dominio` no `.env.prod` |
| `Bad Request (400)` | Domínio fora de `DJANGO_ALLOWED_HOSTS` | Inclua o domínio no `.env.prod` |
| Certificado HTTPS não sai | DNS ainda não aponta para a VM | Espere a propagação e rode `docker restart ssl` |
| `entrypoint.sh: not found` ou `\r` no log | Arquivo salvo com quebra de linha do Windows | O `.gitattributes` força LF; rode `git add --renormalize .` |

---

## Entrega 2: models, migrations, admin e dados fictícios

### Aplicações e models

| App | Model | Relações principais |
|---|---|---|
| `produtores` | **Certificacao** | M2M com Propriedade |
| | **Cultura** (fruta + variedade) | M2M com Propriedade; 1→N Lote |
| | **Produtor** | 1→1 `User`; 1→N Propriedade; 1→N Pedido |
| | **Propriedade** | N→1 Produtor; M2M Cultura e Certificacao; 1→N Lote |
| | **Lote** | N→1 Propriedade e Cultura; 1→N ItemPedido |
| `pedidos` | **Comprador** | 1→1 `User`; 1→N Pedido |
| | **Pedido** | N→1 Comprador e Produtor; 1→N ItemPedido; 1→1 Avaliacao |
| | **ItemPedido** | N→1 Pedido e Lote |
| | **Avaliacao** | 1→1 Pedido |
| | **CotacaoCambio** | independente (USD/EUR diário) |

### Admin customizado

Todos os models têm `list_display`, `list_filter`, `search_fields`, `ordering`,
`list_per_page`, `autocomplete_fields`, `fieldsets` e colunas calculadas com
`@admin.display`. Os inlines refletem as dependências entre os models:

- **Produtor** → Propriedades → Lotes
- **Comprador** → Pedidos
- **Pedido** → Itens + Avaliação
- **Propriedade** usa `filter_horizontal` para Culturas e Certificações

### Regras de negócio validadas

- Quantidade disponível do lote ≤ quantidade colhida.
- Data de colheita não pode estar no futuro.
- O lote só pode ser de uma cultura cadastrada na propriedade.
- Os itens de um pedido precisam ser lotes do produtor do pedido, sem exceder o estoque.
- Só pedidos entregues podem ser avaliados (no máximo uma avaliação por pedido).
- CPF/CNPJ no formato correto conforme o tipo de pessoa; telefone no formato `(87) 99999-9999`.
- Cotação: venda ≥ compra e uma cotação por moeda por dia.

### Dados fictícios

| Tabela | Registros |
|---|---|
| Usuários | 551 |
| Produtores | 250 |
| Propriedades | 420 |
| Lotes | 1.500 |
| Compradores | 300 |
| Pedidos | 1.200 |
| Itens de pedido | 1.952 |
| Avaliações | 717 |
| Cotações de câmbio | 1.044 |
| Culturas (catálogo) | 42 |
| Certificações (catálogo) | 9 |

Os dados são coerentes com o domínio: municípios e perímetros irrigados do
Vale, variedades reais de manga e uva, preços por kg, safras, pedidos e
avaliações.

### Compatibilidade

Até a Entrega 3 o projeto rodava na VM da disciplina (Python 3.8 + Django 3.2). A entrega
final usa Python 3.12 + Django 5.2 e PostgreSQL (Docker); localmente, o SQLite continua funcionando.

---

## Entrega 4: requisitos obrigatórios

### Recuperação de senha por e-mail

Na tela de login há o link **"Esqueceu a senha?"** (`/senha/recuperar/`). O
usuário informa o e-mail da conta e recebe um link que vale 24 horas para criar
uma nova senha. As views são as do próprio Django (`PasswordResetView` e
afins), com templates em `produtores/templates/contas/`.

Para testar localmente, use o `produtor_teste`, cujo e-mail é
`produtor.teste@valefruta.local`. Sem configuração de SMTP, o e-mail **aparece
no terminal do `runserver`**: copie o link de lá e abra no navegador.

Para enviar e-mails de verdade, preencha as variáveis `EMAIL_*` no `.env.prod`
(veja "E-mail de verdade (Gmail)" acima).

### Paginação

A lista "Meus lotes" mostra 10 lotes por página (`?pagina=2`). Para ver a
paginação funcionando, entre com um produtor fictício que tem muitos lotes,
por exemplo `machado.ltda` / `senha123` (43 lotes, 5 páginas). A navegação
fica em `produtores/templates/paginacao.html` e pode ser reaproveitada em
outras listas com `{% include "paginacao.html" with pagina=pagina %}`.

### Humanização

`django.contrib.humanize` na lista de lotes: quantidades e preços com
separador brasileiro (`1.500` kg, `R$ 3,50`), data de colheita como
"hoje"/"ontem" e data de publicação como "há 2 meses" (filtro `tempo_atras` em
`produtores/templatetags/valefruta_extras.py`, porque o `naturaltime` do Django
3.2 tem a tradução pt-BR quebrada). Passe o mouse sobre a
data para ver o valor exato.

### Validação de CPF/CNPJ

Além do formato (máscara), o CPF e o CNPJ de produtores e compradores agora
têm os **dígitos verificadores** conferidos (`cpf_valido` e `cnpj_valido` em
`produtores/models.py`). Teste no admin: edite um produtor e troque o último
dígito do CPF.

### Área do comprador e do produtor

| Página | URL | Quem usa |
|---|---|---|
| Catálogo público com busca, filtros (fruta, cidade, UF, preço, destino), ordenação e paginação | `/` | todos |
| Detalhe do lote, com reputação do produtor e certificações | `/catalogo/lote/<id>/` | todos |
| Carrinho em **sessão anônima** (não precisa de login para montar) | `/carrinho/` | visitante e comprador |
| Finalizar pedido (pede login; o carrinho é mantido) | `/carrinho/finalizar/` | comprador |
| Meus pedidos, com filtro por status | `/pedidos/` | comprador |
| Detalhe do pedido: cancelar (se pendente) e avaliar (se entregue) | `/pedidos/<código>/` | comprador e produtor |
| Pedidos recebidos: aceitar, recusar, enviar e marcar como entregue | `/pedidos/recebidos/` | produtor |
| Propriedades: listar, cadastrar e editar | `/propriedades/` | produtor |
| Criar conta de comprador ou de produtor | `/cadastro/` | visitante |

Regras principais:

- Um carrinho com lotes de produtores diferentes vira **um pedido por
  produtor**.
- A quantidade pedida não pode passar da disponível (conferido ao adicionar ao
  carrinho e de novo, com trava, ao finalizar). Ao finalizar, o estoque do lote
  é baixado; se zerar, o lote fica "Esgotado".
- Pedido recusado ou cancelado devolve a quantidade ao lote.
- Status: pendente → aceito → em transporte → entregue (ou cancelado).
- O produtor recebe **e-mail a cada pedido novo** e o comprador a cada mudança
  de status (`pedidos/notificacoes.py`). Na VM, os e-mails aparecem no
  terminal do `runserver`.
- Só pedidos entregues podem ser avaliados, uma vez. A média aparece na página
  dos lotes do produtor.
- O catálogo só mostra lotes disponíveis, com estoque e dentro da validade
  (colheita + dias de validade).

**Dados fictícios vencidos:** o `popular_banco` gera os lotes com data de
referência 30/09/2026, então com o tempo todos vencem e o catálogo fica vazio.
Para trazê-los para a data de hoje:

```bash
python manage.py renovar_lotes
```

Rode de novo sempre que o catálogo esvaziar. No Docker ele já roda a cada vez que o container `web` sobe.

**Cadastro facilitado:** CPF, CNPJ e telefone podem ser digitados só com números (o
sistema coloca a pontuação e ainda confere os dígitos verificadores do
CPF/CNPJ). A senha só precisa ter 8 caracteres.

**Usuários para testar:** produtor `produtor_teste` / `valefruta2026`;
compradores fictícios com senha `senha123` (por exemplo `agatha.costa`); ou
crie uma conta nova em `/cadastro/`.

### API externa: cotação do dólar e do euro

O site consome a [AwesomeAPI](https://docs.awesomeapi.com.br/api-de-moedas)
(gratuita, sem cadastro), em `pedidos/cotacoes.py`:

- `GET https://economia.awesomeapi.com.br/json/last/USD-BRL,EUR-BRL` devolve
  JSON com `bid` (compra), `ask` (venda) e `create_date` de cada moeda.
- O resultado é gravado no model `CotacaoCambio` (uma linha por moeda por dia).
- O catálogo mostra o dólar e o euro do dia; lotes de exportação mostram o
  preço em US$/kg; o detalhe do lote mostra o preço em US$ e em €.
- Quando ainda não há cotação de hoje, o catálogo busca sozinho (no máximo uma
  tentativa a cada 10 minutos). Se a API não responder, usa a última cotação
  salva e avisa na tela.
- Para forçar a atualização (ou agendar no servidor):

```bash
python manage.py atualizar_cotacoes
```

Se o servidor não conseguir acessar a API, o site mostra a última cotação salva.

### Testes automatizados

```bash
python manage.py test
```

São 38 testes: validação de CPF/CNPJ, filtro de culturas, paginação,
humanização, recuperação de senha, catálogo e filtros, carrinho anônimo,
pedidos (divisão por produtor, baixa e devolução de estoque), status,
permissões, e-mails, avaliação, cadastros, a API de cotação (com a resposta
simulada, sem internet) e concorrência (regras de estoque no banco, cancelamento
repetido e código de pedido repetido). Passam no SQLite e no PostgreSQL.

### Concorrência resolvida no banco

- **Regras de estoque como CHECK do SQL** (`Lote.Meta.constraints`): o banco
  recusa estoque negativo ou maior que a colheita, venha a escrita de onde vier.
- **Baixa de estoque atômica** (`baixar_estoque` em `pedidos/views.py`):
  `UPDATE ... SET disponivel = disponivel - qtd WHERE disponivel >= qtd`, com `F()`.
  A conta é feita pelo banco, e a condição impede vender mais do que há.
- **Trava de linha** (`select_for_update`): o lote ao finalizar o pedido e o
  pedido ao mudar de status. Dois cliques em "cancelar" ao mesmo tempo não
  devolvem o estoque duas vezes.
- **Código sequencial sem erro 500** (`salvar_com_codigo_unico`): se dois
  pedidos tentarem o mesmo código, o `UNIQUE` do banco recusa o segundo, que
  tenta o próximo número dentro de um savepoint.
