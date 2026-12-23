# 🎭 Bot Eventos SC

Automação inteligente para agregação e distribuição de eventos em Santa Catarina via Discord. O bot realiza web scraping em tempo real de plataformas de ingressos e envia notificações formatadas para canais Discord.

[![Python](https://img.shields.io/badge/Python-3.8+-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Discord.py](https://img.shields.io/badge/Discord.py-2.7.1-7289DA?logo=discord&logoColor=white)](https://discordpy.readthedocs.io/)
[![Selenium](https://img.shields.io/badge/Selenium-4.41.0-green?logo=selenium&logoColor=white)](https://www.selenium.dev/)

## 📋 Sobre

Bot Discord que automatiza a busca de eventos em cidades de Santa Catarina (Florianopolis, Brusque, Blumenau, Balneario Camboriu, Camboriu, Itapema, Porto Belo e Itajai) consultando todos ao mesmo tempo, em **16 sites** e envia as informacoes formatadas em embeds para canais Discord.

**Funcionalidades:**
- 🔍 Consulta 16 sites ao mesmo tempo (4 cidades em ~12 segundos)
- 📰 Inclui festa anunciada so no Instagram, via guia local
- 📤 Integracao com Discord via bot
- 🖼️ Embeds formatados com imagens dos eventos
- 📅 Extracao de datas e informacoes dos eventos
- 🎫 Comando `!detalhes <link>` que le lotes, setores (pista, VIP, feminino, masculino) e precos de um ingresso
- 🚫 Filtro de titulo que descarta stand-up, teatro e fisiculturismo
- 🏙️ Canonizacao de cidade (busca por "Itajai" ou "praia brava" encontra os eventos de Itajai)
- 🔎 Deduplicacao automatica de eventos entre sites
- 📊 Resumo por site, avisando quando um site saiu do ar ou mudou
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
| `!buscar <casa/festa>` | Busca pelo nome da casa, aceitando parte do nome (ex: `!buscar viva` acha o Viva Beach Club; `!buscar viva;surreal` busca as duas) |
| `!eventos` | Alias para `!buscar` |
| `!recentes <cidade/casa>` | Eventos dos **próximos 4 dias** já com ingressos, preços e média (ex: `!recentes Itajaí`) |
| `!detalhes <link>` | Mostra lotes, setores e preços de um ingresso (use o link enviado pela automação) |
| `!cidades` | Lista as cidades disponíveis para busca |
| `!sites` | Lista os sites consultados |
| `!parar` | Cancela a busca em andamento (alias: `!cancelar`) |
| `!ajuda` | Exibe a lista de comandos disponíveis |

### Exemplo de Uso

```
User: !buscar Itajaí
Bot: 🚀 Buscando em Itajaí — 16 sites de uma vez...
Bot: [até 10 eventos por mensagem, em ordem de data]
Bot: ✅ 120 evento(s), em ordem de data.
Bot: [Embed 📊 Resumo por Site]

User: !recentes praia brava
Bot: ⏰ Procurando Itajaí, de 22/12 a 25/12...
Bot: [um embed por evento, com 🎫 Ingressos: setor · lote · preço · taxa]
Bot: [Embed 📊 Resumo — média, mais barato e mais caro]

User: !detalhes https://www.blueticket.com.br/evento/...
Bot: [Embed: PISTA FEMININO - Meia-entrada — R$ 70,00 · Lote 1 · R$ 9,10 taxa, ...]
```

### Filtros aplicados na busca

- **Cidade:** só eventos da cidade pedida. Acento não importa, e `praia brava` vale como Itajaí.
- **Título:** descarta stand-up, teatro e fisiculturismo pelo **título** (nunca pelo local), além
  de estacionamento e translado vendidos como evento.
- **Repetidos:** a mesma festa em vários sites aparece uma vez só.

### Busca por casa

O mapa [`scrapers/casas.json`](scrapers/casas.json) diz em que cidade fica cada casa, então
`!buscar viva` vai direto a Itajaí. Casa fora do mapa é procurada em todas as cidades. Para
incluir casas novas:

```bash
python mapear_casas.py            # mostra o que falta
python mapear_casas.py --gravar   # grava no casas.json
```

### Um site parou de trazer eventos?

```bash
python test_scrapers.py           # consulta todos e aponta quem quebrou
```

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
├── bot_discord.py              # Comandos do Discord
├── scrapers/
│   ├── agregador.py            # Catálogo de sites, execução paralela, filtros e repetidos
│   ├── evento.py               # Modelo de evento e montagem do embed
│   ├── rede.py                 # Acesso HTTP
│   ├── navegador.py            # Chrome headless (só onde HTTP não serve)
│   ├── detalhes.py             # Lotes, setores e preços
│   ├── datas.py                # Datas dos sites e janela do !recentes
│   ├── helpers.py              # Texto, cidade, casa, título e preço
│   ├── casas.py / casas.json   # Mapa casa -> cidade
│   └── <site>.py               # Um arquivo por site
├── mapear_casas.py             # Descobre casas novas
├── test_datas.py               # Testes offline
├── test_recentes.py            # Testes offline
├── test_scrapers.py            # Check-up dos sites reais
├── test_comandos.py            # Roda um comando do bot sem Discord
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

| Site | URL | Casas de destaque |
|------|-----|-------------------|
| Ingresso Nacional | ingressonacional.com.br | Viva, Playa, Isla |
| Blueticket | blueticket.com.br | Music Park BC, Amaité |
| Guichê Web | guicheweb.com.br | Greenvalley, The Forest |
| Pensa no Evento | pensanoevento.com.br | Juistreet, Don't Tell Mama, Balbúrdia |
| GYT | gyt.com.br | Hike, Panda Bar, Quina Brava |
| Tá On Ticket | taonticket.com.br | Aura |
| Ingresse | ingresse.com | Surreal Park, P12 |
| Sympla | sympla.com.br | Maandhoo, Vai Tê Samba |
| Meaple | meaple.com.br |  |
| Zig | zig.tickets |  |
| Aqui Tem Ingressos | aquitemingressos.com.br | Brusque |
| Minha Entrada | minhaentrada.com.br |  |
| Bilheteria Digital | bilheteriadigital.com |  |
| Ingresso Digital | ingressodigital.com |  |
| eTicket Center | eticketcenter.com.br |  |
| Roteiro BC (guia) | roteirobc.com.br | Shed, Pista Clube e o que só sai no Instagram |

## 📦 Dependências

- **discord.py** (2.7.1) - Biblioteca para interagir com Discord API
- **aiohttp** (3.13.3) e **beautifulsoup4** (4.14.3) - Leitura dos sites por HTTP
- **selenium** (4.41.0) - Chrome, só onde o HTTP não serve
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

**Última atualização:** Dezembro 2026
