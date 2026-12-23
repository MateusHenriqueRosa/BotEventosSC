# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Discord bot that lists parties and shows in Santa Catarina (SC), Brazil. It queries 16 sites at once (15 ticket platforms + one local guide), removes duplicates, sorts by date and posts embeds. Written in Portuguese (BR): user-facing strings, logs, names and comments.

Focus is **baladas, festas e shows** — not theatre, courses, sports or kids' events.

## Commands

```bash
python bot_discord.py                        # run locally (needs Chrome installed)
docker compose up -d --build                 # production (VPS)
cd /root/BotEventosSC && git pull && docker compose up -d --build   # deploy

# Offline tests — fast, exit 1 on failure. Run these first.
python test_datas.py
python test_recentes.py

# Against the real sites, no Discord needed
python test_scrapers.py                      # health check: which site is broken?
python test_scrapers.py Itajaí gyt           # list one site's events
python test_comandos.py recentes Itajaí      # run a real bot command, print the channel
python test_comandos.py buscar "viva;surreal"

python mapear_casas.py [--gravar]            # find venues missing from casas.json
```

On this Windows machine `python` is a pyenv `.bat` shim that breaks on multi-line `-c` and on `|` in arguments; use a script file or call `python.exe` by full path.

## Architecture

```
bot_discord.py     commands, argument parsing (classificar_alvo), sending in batches
scrapers/
  agregador.py     CATALOGO of sites, parallel run, cache, filters, dedup  <- start here
  evento.py        Evento dataclass, identity keys, montar_embed
  rede.py          HTTP (aiohttp), schema.org reader, LayoutMudou
  navegador.py     headless Chrome — blocking, only via asyncio.to_thread
  detalhes.py      ticket prices/lots for !detalhes and !recentes
  datas.py         date parsing, Brasília "today", the 4-day window
  helpers.py       text, city, venue, title and price utilities
  casas.py/.json   venue -> city map
  <site>.py        one per site: only reads the site, returns list[Evento]
```

### How a search runs

`coletar(cidades, cancelar)` turns the cities into the smallest set of requests each site needs (its **alvo**: `"*"` when the site returns the whole state, a city, or a region), runs every HTTP site concurrently and the Chrome sites in one thread, then `organizar()` filters by city/title/past date, `remover_repetidos()` merges duplicates, and the result is sorted by date. Each (site, alvo) is cached for 10 minutes. Four cities take ~12 s cold; it was ~280 s when everything went through Chrome sequentially.

**Never call blocking code (Selenium, `time.sleep`) from a coroutine** — it freezes the whole bot, including `!parar`. Use `asyncio.to_thread`.

### HTTP first, Chrome only when needed

Chrome is used by **Blueticket** and **Guichê Web** (both refuse non-browser clients — keep it that way, don't work around the block) and by `detalhes.py` when the price only appears after JavaScript. Everything else is a plain GET. Before adding a Chrome scraper, look for a public JSON or data embedded in the HTML.

### Site notes

- **Ingresso Nacional**: one public JSON has every event (needs the site's own Referer). `IDCategoria` 0 is a *venue page* → `/{UrlCasa}`; anything else is an event → `/evento/{id}/{slug}`. Mixing them lands on the homepage and `!detalhes` finds nothing. Categories 3/4 are courses, sports and fairs, and are dropped.
- **Blueticket**: the city filter is really a *region* filter — every city except Florianópolis returns the same list, so it needs one load per region.
- **Guichê Web**: searching `balneario-camboriu` returns nothing; `camboriu` returns both cities.
- **GYT**: small server. Opening all 32 event pages in parallel drove it to 35 s responses, so the city comes from `casas.json` and only unknown venues are looked up, one at a time.
- **Ingresse**: API times are UTC. Prices live on another page (`externalLink`), one collapsed panel per sector.
- **Roteiro BC** (`guia=True`) is a local guide, not a ticket seller. It covers what no other source does: parties announced only on Instagram, and venues on platforms closed to bots (Pista Clube on Shotgun, Shed on PeoplePass). It is last in `CATALOGO`: when the party also came from a ticket site, that version wins and only takes the missing time/price from the guide. Don't scrape Instagram.

### Knowing when a scraper breaks

Sites change their HTML and a broken selector looks exactly like "no events". A scraper must raise `LayoutMudou` when the page loads but nothing it looks for is there; the bot then shows `❌ site: o site mudou` instead of `0`. In Dec/2026 Blueticket and Pensa no Evento had been silently returning zero.

### Dates

- "Today" is always `hoje_br()`, never `date.today()`: the container runs in UTC, so after 21h Brasília the latter is already tomorrow and hides that night's parties.
- `parse_periodo()` returns `(start, end)`. A missing year means the next occurrence.
- `JANELA_DIAS = 4` includes today (on the 24th it goes to the 27th).

### Venue search

`classificar_alvo()` splits the argument by `;` into cities and venues. An event must match **any** of the venues typed, and **all** words of that venue at a word start (`viva` matches "Viva Beach Club", not "Conviva"). `casas.json` is an optimisation, never a limit: unknown venues are searched everywhere, and a known venue with no results in its city is retried in all of them.

The title filter (`titulo_bloqueado`: stand-up, teatro, fisiculturismo) looks only at the title, never at the venue.

## Adding a site

1. `scrapers/newsite.py` with `NOME` and `async def buscar(http, alvo) -> list[Evento]` (or `def buscar(driver, alvo, cancelar)` if it truly needs Chrome). Return everything the site has; don't filter by city or title there.
2. Raise `LayoutMudou` when the expected structure is missing.
3. Add a `Site(...)` to `CATALOGO` in `agregador.py`. This also puts it in `!sites` and in the `!detalhes` allowlist.
4. If its URLs carry an event id, add the pattern to `_ID_NA_URL` in `evento.py` so duplicates are recognised.

## Environment

- `BOT_TOKEN` (required), `CANAL_ID` (0 = any channel)
- Docker uses `shm_size: "256m"` for Chrome; ChromeDriver is cached at build time
- At most 2 Chrome instances at once (`navegador.py`), ~400 MB each
