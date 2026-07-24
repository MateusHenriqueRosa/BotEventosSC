# 🎭 Bot Eventos SC

Automação inteligente para agregação e distribuição de eventos em Santa Catarina via Discord. O bot realiza web scraping em tempo real de plataformas de ingressos e envia notificações formatadas para canais Discord.

[![Python](https://img.shields.io/badge/Python-3.8+-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Discord.py](https://img.shields.io/badge/Discord.py-2.7.1-7289DA?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/)
[![Selenium](https://img.shields.io/badge/Selenium-4.41.0-green?logo=selenium&logoColor=white)](https://www.selenium.dev/)

## 📋 Sobre

Bot Discord que automatiza a busca de eventos em cidades de Santa Catarina (Florianopolis, Brusque, Blumenau, Balneario Camboriu, Camboriu, Itapema, Porto Belo e Itajai) atraves de web scraping com Selenium em **9 sites de ingressos** e envia as informacoes formatadas em embeds para canais Discord.

**Funcionalidades:**
- 🔍 Web scraping automatico de 9 plataformas de ingressos
- 📤 Integracao com Discord via bot
- 🖼️ Embeds formatados com imagens dos eventos
- 📅 Extracao de datas e informacoes dos eventos
- 🎫 Comando `!detalhes <link>` que le lotes, setores (pista, VIP, feminino, masculino) e precos de um ingresso
- 🚫 Filtro de titulo que descarta stand-up, teatro e fisiculturismo
- 🏙️ Canonizacao de cidade (busca por "Itajai" ou "praia brava" encontra os eventos de Itajai)
- 🔎 Deduplicacao automatica de eventos entre sites
- 📊 Resumo por site ao final de cada busca
- 🐳 Suporte a containerizacao com Docker
- ☁️ Deploy pronto para Render

## 🚀 Quick Start

### Pré-requisitos

- Python 3.8+
- Git
- Conta Discord com permissões para criar bots
- Token do bot Discord

### Instalação

1. Clone o repositório:
```bash
git clone https://github.com/Eduardokohler/BotEventosSC.git
cd BotEventosSC
```

2. Crie um ambiente virtual:
```bash
# Windows
python -m venv venv
venv\Scripts\activate

# Linux/macOS
python3 -m venv venv
source venv/bin/activate
```

3. Instale as dependências:
```bash
pip install -r requirements.txt
```

4. Configure as variáveis de ambiente:
```bash
# Copie o arquivo de exemplo
cp .env.example .env

# Edite o .env com suas credenciais
# BOT_TOKEN=seu_token_aqui
# CANAL_ID=seu_canal_id_aqui
```

5. Execute o bot:
```bash
python bot_discord.py
```

## 📖 Uso

### Comandos do Bot

| Comando | Descrição |
|---------|-----------|
| `!buscar` | Inicia a busca de eventos nas cidades padrão |
| `!buscar <cidade>` | Busca em uma cidade específica (ex: `!buscar Florianópolis`) |
| `!buscar <c1>;<c2>` | Busca em múltiplas cidades (ex: `!buscar Blumenau;Itajaí`) |
| `!buscar <casa/festa>` | Busca pelo nome da casa, aceitando parte do nome (ex: `!buscar viva` acha o Viva Beach Club) |
| `!eventos` | Alias para `!buscar` |
| `!recentes <cidade/casa>` | Eventos dos **próximos 4 dias** já com ingressos, preços e média (ex: `!recentes Itajaí`) |
| `!detalhes <link>` | Mostra lotes, setores e preços de um ingresso (use o link enviado pela automação) |
| `!cidades` | Lista as cidades disponíveis para busca |
| `!sites` | Lista os 9 sites de ingressos consultados |
| `!parar` | Cancela a busca em andamento (alias: `!cancelar`) |
| `!ajuda` | Exibe a lista de comandos disponíveis |

### Exemplo de Uso

```
User: !buscar
Bot: 🚀 Iniciando automação...
Bot: 🔍 Iniciando busca de eventos...
Bot: 📍 Pesquisando em: Blumenau
Bot: [Embed com evento encontrado]
Bot: ✅ Busca concluída! Total de eventos encontrados: 15

User: !detalhes https://www.blueticket.com.br/evento/41332/...
Bot: 🔎 Buscando lotes e preços em Blueticket...
Bot: [Embed: PISTA FEMININO - Meia-entrada — R$ 70,00 · Lote 1 · R$ 9,10 taxa, ...]

User: !recentes Itajaí
Bot: ⏰ Procurando eventos em Itajaí entre 24/07 a 27/07...
Bot: 🎯 14 evento(s) entre 24/07 a 27/07. Buscando ingressos e preços...
Bot: [Embed por evento, com 📅 Quando e 🎫 Ingressos (setor · lote · taxa)]
Bot: [Embed 📊 Resumo — 34 ingressos · média R$ 62,50 · de R$ 15,00 a R$ 140,00]
```

### Busca por casa é direta

O bot tem um mapa casa → cidade em [`scrapers/casas.json`](scrapers/casas.json), então
`!buscar viva` já sabe que o Viva Beach Club fica em **Itajaí** e busca só lá, em vez de
varrer as 8 cidades:

```
User: !buscar viva
Bot: 🚀 Viva Beach Club fica em Itajaí — buscando só lá.
```

Casa que ainda não está no mapa continua sendo encontrada — o bot avisa e varre todas as
cidades (mais lento). Para ampliar o mapa a partir dos próprios sites:

```bash
python mapear_casas.py Itajaí            # mostra as casas encontradas
python mapear_casas.py Itajaí --gravar   # grava as novas no casas.json
```

### `!recentes` — o que sai no fim

O comando junta os eventos dos 9 sites, mantém só os que acontecem nos **próximos 4 dias**
(hoje incluído), abre cada ingresso para ler **setor, lote, preço e taxa**, e fecha com a
**média de preços** (mais barato e mais caro também). Aceita cidade ou nome de casa.
Como abre uma página por evento, os preços são lidos dos 12 primeiros — para os demais o
próprio bot sugere o `!detalhes <link>`.

### Filtros aplicados na busca

- **Cidade:** cada card é conferido contra a cidade pesquisada. O nome digitado é canonizado
  para a forma com acento (`Itajai` → `Itajaí`), e `praia brava` é tratado como `Itajaí`.
- **Categoria:** sites com categoria (Blueticket, Pensa no Evento, eTicket Center, Ingresso
  Digital) buscam apenas baladas/festas/shows.
- **Título:** eventos cujo **título** contém stand-up, teatro ou fisiculturismo/bodybuilder são
  descartados (não afeta o local/venue).

## 🔧 Configuração

### Variáveis de Ambiente (.env)

```env
# Token do bot Discord
BOT_TOKEN=seu_token_discord_aqui

# ID do canal onde o bot vai responder (0 = qualquer canal)
CANAL_ID=seu_canal_id_aqui
```

### Criar um Bot Discord

1. Acesse [Discord Developer Portal](https://discord.com/developers/applications)
2. Clique em "New Application"
3. Vá para "Bot" e clique em "Add Bot"
4. Copie o token em "TOKEN"
5. Em "OAuth2" → "URL Generator", selecione:
   - Scopes: `bot`
   - Permissions: `Send Messages`, `Embed Links`, `Read Message History`
6. Use a URL gerada para adicionar o bot ao seu servidor

Veja [COMO_CRIAR_BOT_DISCORD.md](md/COMO_CRIAR_BOT_DISCORD.md) para instruções detalhadas.

## 🐳 Docker

### Build da imagem

```bash
docker build -t bot-eventos-sc .
```

### Executar container

```bash
docker run -d \
  --name bot-eventos \
  -e BOT_TOKEN=seu_token_aqui \
  -e CANAL_ID=seu_canal_id_aqui \
  bot-eventos-sc
```

## ☁️ Deploy

### Render

O projeto está configurado para deploy automático no Render. Veja [DEPLOY_RENDER.md](md/DEPLOY_RENDER.md) para instruções completas.

**Passos rápidos:**
1. Faça push do código para o GitHub
2. Conecte seu repositório no Render
3. Configure as variáveis de ambiente
4. Deploy automático será iniciado

## 📁 Estrutura do Projeto

```
BotEventosSC/
├── bot_discord.py              # Bot principal com comandos Discord
├── scrapers/                   # Módulo de scrapers
│   ├── __init__.py             # Exports e lista SITES
│   ├── helpers.py              # Utilitários compartilhados (dedup, cidade, casa, filtro de título)
│   ├── detalhes.py             # Extração de lotes/setores/preços + estatísticas
│   ├── datas.py                # Interpreta as datas dos 9 sites (janela do !recentes)
│   ├── coletor.py              # Captura os eventos dos scrapers (usado pelo !recentes)
│   ├── casas.py                # Consulta o mapa casa -> cidade
│   ├── casas.json              # Mapa das casas/baladas por cidade
│   ├── ingresso_nacional.py    # ingressonacional.com.br (SPA AngularJS)
│   ├── blueticket.py           # blueticket.com.br
│   ├── guicheweb.py            # guicheweb.com.br
│   ├── pensanoevento.py        # pensanoevento.com.br (Baladas + Shows + Eventos)
│   ├── minhaentrada.py         # minhaentrada.com.br
│   ├── bilheteriadigital.py    # bilheteriadigital.com
│   ├── aquitemingressos.py     # aquitemingressos.com.br
│   ├── ingressodigital.py      # ingressodigital.com
│   └── eticketcenter.py        # eticketcenter.com.br
├── test_scrapers.py            # Harness de teste dos scrapers (sem Discord)
├── test_detalhes.py            # Harness de teste do !detalhes (sem Discord)
├── test_datas.py               # Testes do parser de datas (offline)
├── test_recentes.py            # Testes da lógica do !recentes (offline)
├── test_recentes_real.py       # Integração do !recentes com scrapers reais
├── test_recentes_e2e.py        # Executa o comando !recentes ponta a ponta
├── mapear_casas.py             # Descobre casas por cidade e atualiza casas.json
├── requirements.txt            # Dependências Python
├── Dockerfile                  # Configuração Docker
├── docker-compose.yml          # Orquestração Docker
├── .env.example               # Template de variáveis de ambiente
├── .gitignore                 # Arquivos ignorados pelo Git
├── README.md                  # Este arquivo
└── md/
    ├── COMO_CRIAR_BOT_DISCORD.md
    ├── COMO_CONFIGURAR_DISCORD.md
    └── DEPLOY_RENDER.md
```

## 🌐 Sites Consultados

| Site | URL |
|------|-----|
| Ingresso Nacional | ingressonacional.com.br |
| Blueticket | blueticket.com.br |
| Guichê Web | guicheweb.com.br |
| Pensa no Evento | pensanoevento.com.br |
| Minha Entrada | minhaentrada.com.br |
| Bilheteria Digital | bilheteriadigital.com |
| Aqui Tem Ingressos | aquitemingressos.com.br |
| Ingresso Digital | ingressodigital.com |
| eTicket Center | eticketcenter.com.br |

## 📦 Dependências

- **discord.py** (2.7.1) - Biblioteca para interagir com Discord API
- **selenium** (4.41.0) - Framework de automação web
- **webdriver-manager** (4.0.2) - Gerenciamento automático de drivers
- **python-dotenv** (1.0.0) - Carregamento de variáveis de ambiente

## 🔐 Segurança

- ✅ Credenciais armazenadas em `.env` (não commitadas)
- ✅ Tokens não expostos no código
- ✅ `.env` incluído no `.gitignore`
- ✅ Validação de configuração antes de executar

## 🐛 Troubleshooting

### Bot não conecta
- Verifique se o `BOT_TOKEN` está correto no `.env`
- Confirme que o bot tem permissões no servidor Discord
- Verifique a conexão com a internet

### Eventos não encontrados
- O site pode ter mudado sua estrutura HTML
- Verifique os seletores CSS no módulo `scrapers/` correspondente
- Consulte os logs para identificar erros específicos por scraper

### Erro de WebDriver
- Execute `pip install --upgrade webdriver-manager`
- Limpe o cache: `rm -rf ~/.wdm/` (Linux/macOS) ou `rmdir %USERPROFILE%\.wdm` (Windows)

### Eventos não encontrados ao executar
- O site pode ter mudado sua estrutura HTML
- Verifique os seletores no arquivo do scraper em `scrapers/`
- Teste a conexão com o site manualmente

## 📝 Logs

Os logs são exibidos no console durante a execução. Para persistência, considere adicionar logging a arquivo:

```python
import logging
logging.basicConfig(filename='bot.log', level=logging.INFO)
```

## 🤝 Contribuindo

Contribuições são bem-vindas! Por favor:

1. Faça um Fork do projeto
2. Crie uma branch para sua feature (`git checkout -b feature/AmazingFeature`)
3. Commit suas mudanças (`git commit -m 'Add some AmazingFeature'`)
4. Push para a branch (`git push origin feature/AmazingFeature`)
5. Abra um Pull Request

## 👨‍💻 Autor

**Eduardo Kohler**
- GitHub: [@Eduardokohler](https://github.com/Eduardokohler)

## 📞 Suporte

Para dúvidas ou problemas, abra uma [Issue](https://github.com/Eduardokohler/BotEventosSC/issues) no repositório.

---

**Última atualização:** Julho 2026
