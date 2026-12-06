# ValeFruta

Vitrine digital que conecta produtores de frutas do Vale do São Francisco
(Petrolina-PE, Juazeiro-BA e região) a compradores: feirantes, mercados,
restaurantes, distribuidores, indústrias de polpa e exportadores.

Projeto da disciplina **Sistemas Distribuídos (CCMP0054) – UNIVASF**, em Python + Django.

---

## Como rodar na máquina virtual da disciplina (`sd`)

O ambiente oficial é a VM criada pelo pacote `sd.zip`
(VirtualBox + Vagrant, Ubuntu 20.04, **Python 3.8 e Django 3.2**).
O projeto é compatível com esse ambiente.

### 1. Onde colocar o projeto

O conteúdo desta pasta deve ficar em `sd\web-folder\pws`, com o `manage.py`
logo no primeiro nível:

```
sd\                         ← pasta onde está o Vagrantfile
 ├── Vagrantfile
 ├── scripts\
 ├── resources\
 └── web-folder\
      └── pws\              ← o projeto ValeFruta fica aqui
           ├── manage.py
           ├── db.sqlite3
           ├── requirements.txt
           ├── produtores\
           ├── pedidos\
           └── valefruta\
```

Dentro da VM essa pasta aparece como `/vagrant/web-folder/pws`. É esse caminho
que o script ao entrar na VM.

### 2. Liberar o acesso pelo `localhost` (uma vez só)

Em alguns computadores, o firewall ou o antivírus do Windows bloqueia o acesso
ao IP da VM (`192.168.56.100`). Para não depender dele, adicione esta linha ao
`Vagrantfile`, logo abaixo da linha comentada `#config.vm.network "forwarded_port"...`:

```ruby
config.vm.network "forwarded_port", guest: 8000, host: 8000
```

Ela redireciona a porta 8000 da VM para a porta 8000 do Windows.

### 3. Ligar a VM

No PowerShell (ou Prompt de Comando), dentro da pasta `sd`:

```
vagrant up
```

Se a VM já estava ligada quando você alterou o `Vagrantfile`, use
`vagrant reload` para aplicar a mudança. Durante a inicialização deve aparecer
a linha `8000 (guest) => 8000 (host)`.

### 4. Entrar na VM

```
vagrant ssh
```

> ⚠️ **O terminal vai parecer travado.** É o comportamento esperado. Ao entrar,
> o script ativa o ambiente virtual, entra em
> `/vagrant/web-folder/pws` e inicia o Django com o depurador `debugpy` em modo
> de espera (`--wait-for-client`). O servidor fica parado até o VS Code se
> conectar na porta 8001.
>
> Para rodar sem depurador, aperte **Ctrl+C**. Vai aparecer o prompt:
> `(venv) vagrant@sd:/vagrant/web-folder/pws$`

### 5. Instalar as dependências (só na primeira vez)

```bash
pip install -r requirements.txt
```

O Django já vem instalado na VM. Na prática este comando só instala o
**Faker**, usado para gerar os dados fictícios.

### 6. Iniciar o servidor

```bash
python manage.py runserver 0:8000
```

O `0:8000` é obrigatório: sem ele o Django só aceita conexões de dentro da
própria VM, e o navegador do Windows não consegue acessar.

Deixe esse terminal aberto enquanto usa o sistema. Para parar o servidor,
use **Ctrl+C**.

### 7. Acessar o admin

No navegador do Windows:

| | |
|---|---|
| **URL** | http://localhost:8000/admin/ |
| **Usuário** | `admin` |
| **Senha** | `admin123` |

Se o seu computador não bloquear a rede da VM, também funciona
http://192.168.56.100:8000/admin/.

### 8. Desligar a VM

Saia da VM com `exit` e, no PowerShell:

```
vagrant halt
```

Prefira `vagrant halt` a `vagrant suspend` ou a simplesmente fechar a janela.
Quando a VM é suspensa e depois retomada, a rede às vezes volta sem configuração.

---

## Como publicar numa VM Linux na nuvem (produção)

Funciona em qualquer VM Ubuntu 20.04 ou mais nova (AWS, Azure, Google Cloud,
Oracle Cloud, servidor da universidade...). O caminho de uma requisição fica assim:

```
Navegador ──HTTP :80──▶ Nginx ──▶ Gunicorn (127.0.0.1:8000) ──▶ Django ──▶ SQLite
                          └── /static/ servido direto pelo Nginx
```

Arquivos usados (pasta `deploy/`):

| Arquivo | Para que serve |
|---|---|
| `instalar_vm.sh` | instala tudo e (re)inicia os serviços |
| `env.example` | modelo do `.env` (chave secreta, DEBUG, hosts, e-mail) |
| `valefruta.service` | serviço do systemd que mantém o Gunicorn rodando |
| `valefruta-tarefas.service` / `.timer` | roda `renovar_lotes` e `atualizar_cotacoes` todo dia às 06:00 |
| `nginx-valefruta.conf` | proxy reverso do Nginx na porta 80 |

### Passo a passo

1. Crie a VM e libere a **porta 80** (e 22 para o SSH) no firewall/grupo de segurança do provedor.
2. Entre por SSH e clone o projeto:
   ```bash
   sudo apt-get update && sudo apt-get install -y git
   git clone https://github.com/thallesinacio/ValeFruta_SD.git
   cd ValeFruta_SD
   ```
3. Rode o instalador (ele descobre o IP público sozinho; se quiser, passe o IP ou domínio):
   ```bash
   sudo bash deploy/instalar_vm.sh            # ou: sudo bash deploy/instalar_vm.sh 1.2.3.4
   ```
   Ele instala Python/Nginx, cria o `.venv`, gera um `.env` com chave secreta nova e
   `DEBUG=0`, roda `migrate`, `collectstatic`, `renovar_lotes` e `atualizar_cotacoes`,
   e ativa os serviços.
4. Acesse `http://IP-DA-VM/`.

### Atualizar depois de um `git pull`

```bash
cd ValeFruta_SD && git pull && sudo bash deploy/instalar_vm.sh
```

### Comandos úteis

```bash
sudo systemctl status valefruta          # o Gunicorn está rodando?
sudo journalctl -u valefruta -f          # logs (e e-mails, se não houver SMTP)
sudo systemctl restart valefruta         # reinicia após mudar o .env
sudo .venv/bin/python manage.py createsuperuser   # novo admin
```

Para usar HTTPS com um domínio: `sudo apt install certbot python3-certbot-nginx`,
`sudo certbot --nginx -d seu.dominio`, depois `HTTPS=1` no `.env` e reinicie o serviço.

## Como rodar direto no Windows, sem a VM (opcional)

Requer Python 3.8 ou superior.

```
cd caminho\da\pasta\ValeFruta
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python manage.py runserver
```

Acesse http://localhost:8000/admin/ com as mesmas credenciais.

> Antes de zipar uma entrega, apague a pasta `.venv`: ela tem centenas de MB e
> não faz parte do projeto.

---

## Recriar os dados fictícios

O `db.sqlite3` já vem com as migrations aplicadas e todas as tabelas populadas.
Para apagar e gerar os dados de novo:

```bash
python manage.py popular_banco --limpar
```

O comando usa Faker `pt_BR` com semente fixa, então sempre gera os mesmos dados.
Ele também recria o superusuário `admin` / `admin123`. Os 550 usuários
fictícios (produtores e compradores) usam a senha `senha123`, mas não têm
acesso ao admin.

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
| Terminal parado logo após o `vagrant ssh` | Django esperando o depurador (`debugpy`) | **Ctrl+C** e depois `python manage.py runserver 0:8000` |
| Navegador não abre `192.168.56.100:8000` | Firewall/antivírus do Windows bloqueando a rede da VM | Use o redirecionamento de porta (passo 2) e acesse `localhost:8000` |
| Navegador não abre `localhost:8000` | Servidor rodando sem o `0:` ou VM sem o redirecionamento | Confira o passo 6 e rode `vagrant reload` |
| `vagrant reload` diz que a porta 8000 está em uso | Outro programa usando a porta 8000 no Windows | Troque `host: 8000` por `host: 8080` e acesse `localhost:8080` |
| `database is locked` ou `disk I/O error` | SQLite na pasta compartilhada entre Windows e VM | Copie o projeto para dentro da VM (`cp -r /vagrant/web-folder/pws ~/`) e rode de lá |
| Página abre como `https://` e dá erro | Navegador forçando HTTPS | Digite `http://` no endereço ou use uma aba anônima |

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

Testado com Python 3.8 + Django 3.2.4 (VM da disciplina) e com Python 3.11 + Django 5.2.

---

## Entrega 4: requisitos obrigatórios

### Recuperação de senha por e-mail

Na tela de login há o link **"Esqueceu a senha?"** (`/senha/recuperar/`). O
usuário informa o e-mail da conta e recebe um link que vale 24 horas para criar
uma nova senha. As views são as do próprio Django (`PasswordResetView` e
afins), com templates em `produtores/templates/contas/`.

Para testar na VM, use o `produtor_teste`, cujo e-mail é
`produtor.teste@valefruta.local`. Sem configuração de SMTP, o e-mail **aparece
no terminal do `runserver`**: copie o link de lá e abra no navegador.

Para enviar e-mails de verdade (no PythonAnywhere, por exemplo), defina as
variáveis de ambiente antes de iniciar o Django. Com Gmail, use uma
[senha de app](https://myaccount.google.com/apppasswords), não a senha normal:

```bash
export EMAIL_HOST=smtp.gmail.com
export EMAIL_PORT=587
export EMAIL_HOST_USER=conta@gmail.com
export EMAIL_HOST_PASSWORD=senha-de-app
export DEFAULT_FROM_EMAIL="ValeFruta <conta@gmail.com>"
```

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

Rode de novo sempre que o catálogo esvaziar (na VM e no PythonAnywhere).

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

No PythonAnywhere gratuito, o site só acessa sites de uma lista liberada.
Confira se `economia.awesomeapi.com.br` está nela; se não estiver, o site
mostra a última cotação salva.

### Testes automatizados

```bash
python manage.py test
```

São 33 testes: validação de CPF/CNPJ, filtro de culturas, paginação,
humanização, recuperação de senha, catálogo e filtros, carrinho anônimo,
pedidos (divisão por produtor, baixa e devolução de estoque), status,
permissões, e-mails, avaliação, cadastros e a API de cotação (com a resposta simulada, sem internet). Passam no Python 3.8 + Django 3.2
da VM e no Python 3.13 + Django 5.2.
