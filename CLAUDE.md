# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Discord bot that scrapes 9 Brazilian ticket websites for events in Santa Catarina (SC) using Selenium headless Chrome, then posts formatted embeds to a Discord channel. It also has a `!detalhes <link>` command that opens a single ticket page and extracts the lote/setores/preços (batches, sectors, prices). Written in Portuguese (BR).

## Commands

```bash
# Run locally (requires Chrome installed)
python bot_discord.py

# Docker (production on VPS)
docker compose up -d --build
docker compose logs -f

# After code changes on VPS
cd /root/BotEventosSC && git pull && docker compose up -d --build
```

There is no automated test suite, but two manual harnesses exist that run scrapers
without Discord (they print the embeds/tiers to the terminal):

```bash
# Test an event-listing scraper for a city (or "todos")
python test_scrapers.py "Florianópolis" blueticket

# Test the !detalhes extraction against a ticket link (or "todos" for built-in links)
python test_detalhes.py Blueticket
python test_detalhes.py "Nome" "https://www.blueticket.com.br/evento/..."

# Offline unit tests (no network) — run these first, they are fast
python test_datas.py       # date parsing for all 9 site formats
python test_recentes.py    # venue matching, city-vs-venue routing, price stats

# Integration / end-to-end for !recentes (real scrapers, no Discord)
python test_recentes_real.py "Itajaí"        # shows each date parsed + in/out of window
python test_recentes_real.py "Itajaí" viva   # with venue filter
python test_recentes_e2e.py "Itajaí"         # runs the actual !recentes command
```

They use a `MockCanal`/`MockEmbed` pair so no Discord token is needed. Prefer these over
running the full bot when validating a change. `test_datas.py` and `test_recentes.py` exit
non-zero on failure, so they are the quickest regression check.

## Architecture

### Two scraper patterns

Scrapers in `scrapers/` follow one of two calling conventions:

1. **Per-city** — receives a single `cidade` string, called once per city in a loop:
   - `buscar_ingressonacional(canal, cidade, driver, cancelar, eventos_enviados)`
   - `buscar_blueticket(canal, cidade, driver, cancelar, eventos_enviados)`
   - `buscar_guicheweb(canal, cidade, driver, cancelar, eventos_enviados)`
   - `buscar_pensanoevento(canal, cidade, driver, cancelar, eventos_enviados)`

2. **Bulk** — receives `cidades_busca` list, loads one page for all of SC, filters by city in Python:
   - `buscar_minhaentrada(canal, cidades_busca, driver, cancelar, eventos_enviados)`
   - `buscar_bilheteriadigital(canal, cidades_busca, driver, cancelar, eventos_enviados)`
   - `buscar_aquitemingressos(canal, cidades_busca, driver, cancelar, eventos_enviados)`
   - `buscar_ingressodigital(canal, cidades_busca, driver, cancelar, eventos_enviados)`
   - `buscar_eticketcenter(canal, cidades_busca, driver, cancelar, eventos_enviados)`

The orchestration in `bot_discord.py:buscar_eventos()` calls per-city scrapers in a city loop, then bulk scrapers once each. All share a single Selenium `driver` instance (sequential, not parallel) and a shared `eventos_enviados: set` for cross-site deduplication. Before the loop it maps every city through `canonizar_cidade()` (see below).

Two scrapers iterate multiple categories internally, not just one page:
- **Pensa no Evento** loops `TIPOS = ["Baladas", "Shows", "Eventos"]` — many venues (e.g. Hike Brava) are classified under `Eventos`/`Shows`, so searching only `Baladas` misses them.
- **eTicket Center** loops `festa/`, `show/`, `festival/` URLs.
- **Blueticket** loops `CATEGORIAS = ["Baladas", "Festivais", "Shows Nacionais"]` per city.

### Key shared utilities (`scrapers/helpers.py`)

- `criar_driver()` — creates headless Chrome with custom User-Agent hiding "HeadlessChrome"
- `resetar_driver(driver)` — clears cookies and navigates to about:blank between scrapers
- `normalizar_texto(texto)` — strips accents and lowercases for comparison
- `extrair_cidade(texto)` — extracts city name from strings like "Venue - Cidade/SC"
- `cidade_match(texto, cidades_norm)` — substring match of normalized city names (sorted longest-first to prefer "Balneario Camboriu" over "Camboriu")
- `canonizar_cidade(cidade)` — maps a user-typed city to its canonical accented form via `CIDADES_CANONICAS` (e.g. `"Itajai"` → `"Itajaí"`, `"praia brava"` → `"Itajaí"`). **Ingresso Nacional's on-site search is accent-sensitive**, so `!buscar Itajai` (no accent) returned 0 until this canonicalization was added in `buscar_eventos()`.
- `titulo_bloqueado(titulo)` — returns True if the event **title** matches `PADRAO_TITULO_BLOQUEADO` (stand-up, teatro, fisiculturismo/bodybuilder). Every scraper calls it right after extracting `nome` and `continue`s if blocked. It only ever sees the title, never the venue/location.
- `evento_key(nome, data)` — normalized dedup key
- `cancelavel_sleep(segundos, cancelar)` — async sleep that respects cancellation via `asyncio.Event`

### `!detalhes <link>` — ticket detail extraction (`scrapers/detalhes.py`)

`extrair_detalhes(link, driver, cancelar)` opens one ticket page and returns
`{"titulo", "tiers": [{"nome", "preco", "lote", "taxa", "resumo"}]}`. It is a **generic
text extractor**, not per-site: it collects short lines containing a `R$` price from the
document **and from same-origin iframes** (Blueticket renders its ticket panel inside an
iframe), then regex-parses each line into name/price/lote/taxa. Key rules:

- Only lines with ≤2 prices are kept (value + fee), so a single tier is one line.
- `KEYWORDS` filters to real ticket rows (pista, vip, feminino, masculino, meia, social, backstage, área, lote…).
- Names are cleaned by cutting at the first marker (`Valor:`, `Saiba Mais`, `Lote N`, `R$`, `a partir de`) and stripping UI noise.
- `LIXO_RE` drops cart/total lines; `R$ 0,00` is skipped.
- "a partir de R$ X" summary lines are kept only when no detailed tier already has that price (keeps Bilheteria Digital's per-day price, drops Guichê Web's redundant summaries).

The `!detalhes` command in `bot_discord.py` validates the link against `DOMINIOS_PERMITIDOS`
(the 9 `SITES` domains) before fetching, then formats the tiers into an embed. Works well on
Blueticket, Ingresso Nacional, Guichê Web, Pensa no Evento, Aqui Tem Ingressos and Bilheteria
Digital; Ingresso Digital only exposes a base price (sectors are behind the buy flow).

### `!recentes <cidade|casa>` — próximos dias, com preços e média

The scrapers publish each event straight to Discord with `canal.send(embed=...)`. `!recentes`
needs the events *before* publishing (to filter by date, fetch prices and average them), so
instead of rewriting all 9 scrapers it passes a **`ColetorCanal`** (`scrapers/coletor.py`) in
place of the Discord channel — same `send()` signature, but it stores the embeds. Every scraper
formats the description identically (`**📅 Data:** …` / `**📍 Local:** …`), which is what
`embed_para_evento()` reads back; the original embed is kept under `"embed"` so it can be
re-sent without losing colour/image.

`bot_discord.py` is structured around this:
- `_rodar_scrapers(canal, lista, driver, cancelar, eventos_enviados)` — the shared scraper run.
  Works with the real channel (streaming) or a `ColetorCanal` (collecting).
- `coletar_eventos(...)` — runs it with a collector and returns the events as dicts.
- `buscar_eventos(...)` — runs it against the real channel, then the per-site summary.

Flow of `!recentes`: collect → filter by venue tokens (if the arg isn't a city) → keep only
dates inside the window → fetch tiers per event (capped at `MAX_DETALHES_RECENTES = 12`, since
each one opens a page) → send one embed per event with a `🎫 Ingressos` field → final embed
with average/min/max from `resumo_precos()`.

### Date parsing (`scrapers/datas.py`)

Each site writes dates differently (`"24 de julho às 20:30"`, `"25/07/2026 16:00"`,
`"Sab, 25/Jul às 15h"`, `"16 Agos"`, `"de 29/10 até 02/11/2026"`). `parse_data_evento()`
runs every pattern and keeps the **leftmost** match (longest on a tie), which naturally yields
the *start* date of a range — important because `"27 a 28 de agosto"` must give the 27th.
Month names match on their first 3 normalised letters (`"agos"` → `ago`). A missing year is
assumed to be the current one, rolled to the next if the date is over 45 days past.

`JANELA_DIAS = 4` is inclusive of today: on the 24th the window ends on the 27th. Events whose
date can't be parsed (e.g. an Ingresso Nacional *casa* card showing just `"2026"`) are excluded.

### Searching by venue instead of city

`classificar_alvo(args)` in `bot_discord.py` decides what the user typed and returns
`(modo, cidades, tokens, casas_conhecidas)`:

| modo | quando | cidades pesquisadas |
|---|---|---|
| `padrao` | sem argumento | todas as 8 |
| `cidade` | todas as partes separadas por `;` são cidades | as informadas |
| `casa` | a casa está em `scrapers/casas.json` | **só a cidade dela** (rápido) |
| `casa_ampla` | casa fora do mapa | todas as 8 (lento, fallback) |

`casa_match()` exige que **todos** os tokens casem no início de uma palavra — `!buscar viva`
acha "Viva Beach Club" e "VIVA RASA COM…", mas não "Conviva". `!buscar` e `!recentes` aceitam
casa dessa forma.

**`scrapers/casas.json` é uma otimização, nunca um limite.** Sem ele, `!buscar viva` teria que
varrer as 8 cidades só para descobrir que o Viva Beach Club fica em Itajaí. Casa que não está
no mapa continua sendo encontrada — só cai no caminho lento (`casa_ampla`). Cada entrada tem
`nome`, `cidade` e `aliases` (grafias alternativas como `"greenvalley"` numa palavra só; o
match por prefixo já cobre `"green"` → "Green Valley" sem precisar de alias).

Para manter o mapa vivo, `mapear_casas.py` roda os scrapers de verdade, extrai a casa do campo
`local` de cada evento com `nome_da_casa()` e lista o que ainda não está mapeado:

```bash
python mapear_casas.py Itajaí              # dry-run, só mostra
python mapear_casas.py Itajaí --gravar     # grava as novas no JSON
```

Dois detalhes que já morderam e estão cobertos por teste:
- `nome_da_casa()` só corta a cidade quando ela é **sufixo** (`"- Itajaí/SC"`). Cortar de
  qualquer posição transformava "Balbúrdia Cervejeira Itajaí" em "Balbúrdia Cervejeira" e
  "Teatro Municipal de Itajaí" em "Teatro Municipal de".
- `ja_mapeada()` compara nos **dois sentidos**: o site costuma devolver um nome mais longo que
  o cadastrado ("Hike Brava Beach Club Praia Brava" vs "Hike Brava Beach Club"), e
  `buscar_casas()` sozinho não casa nesse sentido.

### Cancellation model

`buscas_ativas: dict[int, asyncio.Event]` maps Discord user ID to an Event. `!parar` sets the event; every scraper checks `cancelar.is_set()` between operations. `MAX_BUSCAS_SIMULTANEAS = 2` limits concurrent Chrome instances.

### Scraper sites are JS-heavy SPAs

Most target sites render via JavaScript. Selenium is required — static HTTP fetches (requests/httpx) will only see "Loading...". When a site changes its HTML structure, the corresponding scraper's CSS selectors need updating. Use browser DevTools or Claude in Chrome to re-map selectors.

Two site quirks worth knowing:
- **Ingresso Nacional is an AngularJS SPA.** There is no search URL; the scraper types the city into the search input, presses Enter, then reads cards (`div.col-sm-6.col-md-3.animated`). Cards have no `href` — the URL must be rebuilt from the Angular scope, mirroring the site's own `direcionar()` function (`_JS_LINK_EVENTO` in the scraper). There are **two card types**: a card with `IDCategoria == 0` is a **casa/venue** → `/{UrlCasa}` (e.g. `/vivabeachclub`); anything else is an **event** → `/evento/{IDEvento}/{urlEvento}` (e.g. `/evento/34613/viva-rasa-...`). Using the root-level casa route for an event silently redirects to the homepage — and then `!detalhes` finds no prices.
- **Blueticket's ticket panel is inside a same-origin iframe.** `!detalhes` must switch into iframes (which `detalhes.py` does) to read the prices.

## Adding a new scraper

1. Create `scrapers/newsite.py` with a function matching one of the two patterns above
2. Export it from `scrapers/__init__.py`
3. Add the site to the `SITES` list in `__init__.py` (this also adds its domain to `!detalhes`'s allowlist)
4. Wire it into `bot_discord.py:buscar_eventos()` — either in the per-city loop or the bulk_scrapers list
5. Use `evento_key()` + `eventos_enviados` set to avoid duplicate sends across sites
6. Call `titulo_bloqueado(nome)` right after extracting the event title and `continue` if it returns True (keeps stand-up/teatro/fisiculturismo out)

## Environment

- `BOT_TOKEN` — Discord bot token (required)
- `CANAL_ID` — Discord text channel ID restricting where `!buscar` works (0 = any channel)
- Docker uses `shm_size: "256m"` for Chrome stability
- ChromeDriver is pre-cached during Docker build via `webdriver-manager`

## Language

All user-facing strings, Discord embeds, log messages, variable names, and comments are in Brazilian Portuguese.
