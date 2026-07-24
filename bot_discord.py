import asyncio
import logging
import os
import re
import urllib.parse
from datetime import date

import discord
from discord.ext import commands
from dotenv import load_dotenv

from scrapers import (
    JANELA_DIAS,
    SITES,
    ColetorCanal,
    buscar_aquitemingressos,
    buscar_bilheteriadigital,
    buscar_blueticket,
    buscar_eticketcenter,
    buscar_guicheweb,
    buscar_ingressodigital,
    buscar_ingressonacional,
    buscar_minhaentrada,
    buscar_pensanoevento,
    canonizar_cidade,
    cancelavel_sleep,
    casa_match,
    cidades_da_casa,
    criar_driver,
    dentro_da_janela,
    eh_cidade,
    nomes_das_casas,
    extrair_detalhes,
    fim_da_janela,
    formatar_data_br,
    formatar_preco,
    parse_data_evento,
    resetar_driver,
    resumo_precos,
    tokens_casa,
)

# Domínios de ingresso aceitos pelo !detalhes (os mesmos 9 sites da automação)
DOMINIOS_PERMITIDOS = {url for _, url in SITES}

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bot_eventos")

BOT_TOKEN = os.getenv("BOT_TOKEN")
try:
    CANAL_ID = int(os.getenv("CANAL_ID", "0").strip())
except ValueError:
    CANAL_ID = 0
MAX_BUSCAS_SIMULTANEAS = 2
# O !recentes abre uma página por evento pra ler os preços — limite pra não
# transformar o comando numa espera de vários minutos.
MAX_DETALHES_RECENTES = 12

cidades = ["Florianópolis", "Brusque", "Blumenau", "Balneário Camboriú", "Camboriú", "Itapema", "Porto Belo", "Itajaí"]

buscas_ativas: dict[int, asyncio.Event] = {}

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)


def parse_cidades(args: str) -> list[str]:
    if not args or not args.strip():
        return []
    return [c.strip() for c in args.split(";") if c.strip()]


def classificar_alvo(args: str) -> tuple[str, list[str], list[str], list[str]]:
    """Decide se o que o usuário digitou é cidade ou nome de casa/festa.

    Devolve (modo, cidades, tokens, casas_conhecidas):
      "padrao"     -> sem argumento; todas as cidades padrão
      "cidade"     -> uma ou mais cidades conhecidas (separadas por ';')
      "casa"       -> casa mapeada em casas.json: busca só na cidade dela
      "casa_ampla" -> casa desconhecida: varre todas as cidades (lento)

    O mapa de casas é só uma otimização — casa fora dele continua sendo
    encontrada, só que varrendo tudo.
    """
    itens = parse_cidades(args)
    if not itens:
        return "padrao", list(cidades), [], []
    if all(eh_cidade(i) for i in itens):
        return "cidade", [canonizar_cidade(i) for i in itens], [], []

    tokens = tokens_casa(args)
    cidades_conhecidas = cidades_da_casa(args)
    if cidades_conhecidas:
        return "casa", cidades_conhecidas, tokens, nomes_das_casas(args)
    return "casa_ampla", list(cidades), tokens, []


def evento_casa_match(evento: dict, tokens: list[str]) -> bool:
    """Casa o termo do usuário com o nome do evento OU o local."""
    if not tokens:
        return True
    return casa_match(evento.get("nome", ""), tokens) or casa_match(evento.get("local", ""), tokens)


async def _rodar_scrapers(canal, lista, driver, cancelar, eventos_enviados) -> dict[str, int]:
    """Roda os 9 scrapers para as cidades e devolve a contagem por site.

    `canal` pode ser o canal do Discord (publica cada evento na hora) ou um
    `ColetorCanal` (guarda os eventos e engole as mensagens de status) — é o
    que permite ao !recentes filtrar antes de publicar.
    """
    resultados: dict[str, int] = {}

    # ── Ingresso Nacional (por cidade) ─────────────────────────────────
    await canal.send("🎟️ **Ingresso Nacional**")
    in_total = 0
    for cidade in lista:
        if cancelar.is_set():
            return resultados
        await canal.send(f"📍 Pesquisando em: **{cidade}**")
        n = await buscar_ingressonacional(canal, cidade, driver, cancelar, eventos_enviados)
        if n == 0 and not cancelar.is_set():
            await canal.send(f"⚠️ Nenhum evento encontrado no Ingresso Nacional para {cidade}")
        in_total += n
    resultados["Ingresso Nacional"] = in_total

    # ── Blueticket + Guichê Web + Pensa no Evento (por cidade) ─────────
    bt_total = 0
    gw_total = 0
    pe_total = 0

    if not cancelar.is_set():
        for cidade in lista:
            if cancelar.is_set():
                break

            resetar_driver(driver)
            bt_total += await buscar_blueticket(canal, cidade, driver, cancelar, eventos_enviados)

            if cancelar.is_set():
                break
            resetar_driver(driver)
            await canal.send(f"🟠 **Guichê Web** em **{cidade}**")
            n = await buscar_guicheweb(canal, cidade, driver, cancelar, eventos_enviados)
            if n == 0 and not cancelar.is_set():
                await canal.send(f"⚠️ Nenhum evento encontrado no Guichê Web para {cidade}")
            gw_total += n

            if cancelar.is_set():
                break
            resetar_driver(driver)
            await canal.send(f"🎉 **Pensa no Evento** em **{cidade}**")
            n = await buscar_pensanoevento(canal, cidade, driver, cancelar, eventos_enviados)
            if n == 0 and not cancelar.is_set():
                await canal.send(f"⚠️ Nenhum evento encontrado no Pensa no Evento para {cidade}")
            pe_total += n

    resultados["Blueticket"] = bt_total
    resultados["Guichê Web"] = gw_total
    resultados["Pensa no Evento"] = pe_total

    # ── Sites bulk (busca SC inteira, filtra por cidade) ───────────────
    bulk_scrapers = [
        ("Minha Entrada", buscar_minhaentrada),
        ("Bilheteria Digital", buscar_bilheteriadigital),
        ("Aqui Tem Ingressos", buscar_aquitemingressos),
        ("Ingresso Digital", buscar_ingressodigital),
        ("eTicket Center", buscar_eticketcenter),
    ]

    for nome_site, scraper_fn in bulk_scrapers:
        if cancelar.is_set():
            break
        resetar_driver(driver)
        resultados[nome_site] = await scraper_fn(canal, lista, driver, cancelar, eventos_enviados)

    return resultados


async def coletar_eventos(lista, driver, cancelar, status=None) -> list[dict]:
    """Roda os scrapers em modo coleta e devolve os eventos como dicts."""
    coletor = ColetorCanal(encaminhar_status=status)
    await _rodar_scrapers(coletor, lista, driver, cancelar, set())
    return coletor.eventos


async def buscar_eventos(canal, cidades_busca: list[str] = None, cancelar: asyncio.Event = None):
    if cancelar is None:
        cancelar = asyncio.Event()
    base = cidades_busca if cidades_busca else cidades
    lista = [canonizar_cidade(c) for c in base]
    eventos_enviados: set = set()

    await canal.send("🔍 Iniciando busca de eventos...")
    driver = criar_driver()

    try:
        resultados = await _rodar_scrapers(canal, lista, driver, cancelar, eventos_enviados)
        total_eventos = sum(resultados.values())

        # ── Resumo por site ────────────────────────────────────────────────
        if not cancelar.is_set():
            resumo_lines = []
            for nome_site, _ in SITES:
                count = resultados.get(nome_site, 0)
                emoji = "✅" if count > 0 else "➖"
                resumo_lines.append(f"{emoji} **{nome_site}:** {count}")

            embed_resumo = discord.Embed(
                title="📊 Resumo por Site",
                description="\n".join(resumo_lines),
                color=0x00ff00
            )
            await canal.send(embed=embed_resumo)
            await canal.send(f"✅ Busca concluída! Total de eventos encontrados: **{total_eventos}**")

    except Exception as e:
        logger.error(f"Erro na automação: {e}")
        await canal.send(f"❌ Erro na automação: {str(e)}")
    finally:
        driver.quit()


@bot.event
async def on_ready():
    print(f'✅ Bot conectado como {bot.user}')
    print(f'ID: {bot.user.id}')
    print('------')


@bot.command(name='buscar')
async def buscar(ctx, *, args: str = None):
    """Comando para iniciar a busca de eventos.

    Uso:
      !buscar                    → cidades padrão
      !buscar Blumenau           → cidade específica
      !buscar Blumenau;Itajaí    → múltiplas cidades
      !buscar Viva Beach Club    → por casa/festa (aceita parte do nome: "viva")
    """
    if CANAL_ID and ctx.channel.id != CANAL_ID:
        await ctx.send("⚠️ Este comando só pode ser usado no canal designado.")
        return

    user_id = ctx.author.id

    if user_id in buscas_ativas:
        await ctx.send("⚠️ Você já tem uma busca em andamento. Use `!parar` para cancelá-la antes de iniciar outra.")
        return

    if len(buscas_ativas) >= MAX_BUSCAS_SIMULTANEAS:
        await ctx.send(f"⚠️ Limite de {MAX_BUSCAS_SIMULTANEAS} buscas simultâneas atingido. Aguarde uma busca terminar.")
        return

    modo, lista, tokens, casas_conhecidas = classificar_alvo(args)

    cancelar = asyncio.Event()
    buscas_ativas[user_id] = cancelar

    try:
        if modo in ("casa", "casa_ampla"):
            # Não é cidade: filtra pelo nome digitado. Se a casa estiver
            # mapeada em casas.json, busca só na cidade dela (bem mais rápido).
            alvo = args.strip()
            if modo == "casa":
                await ctx.send(
                    f"🚀 **{' · '.join(casas_conhecidas)}** fica em **{', '.join(lista)}** — buscando só lá."
                )
            else:
                await ctx.send(
                    f"🚀 Procurando eventos de **{alvo}**...\n"
                    "_Essa casa não está no meu mapa, então vou varrer todas as cidades — pode demorar._"
                )
            driver = criar_driver()
            try:
                todos = await coletar_eventos(lista, driver, cancelar)
            finally:
                driver.quit()

            if cancelar.is_set():
                return

            achados = [e for e in todos if evento_casa_match(e, tokens)]
            if not achados:
                onde = ", ".join(lista)
                await ctx.send(
                    f"😕 Não encontrei eventos de **{alvo}** em **{onde}**.\n"
                    f"_(varri {len(todos)} evento(s) — pode não ter nada em cartaz agora, "
                    f"ou tente um pedaço menor do nome, ex: `!buscar viva`)_"
                )
                return

            await ctx.send(f"✅ **{len(achados)}** evento(s) de **{alvo}**:")
            for ev in achados:
                await ctx.send(embed=ev["embed"])
        else:
            if modo == "cidade":
                await ctx.send(f"🚀 Buscando eventos em: **{', '.join(lista)}**")
            else:
                await ctx.send("🚀 Buscando eventos nas cidades padrão...")
            await buscar_eventos(ctx.channel, lista if modo == "cidade" else None, cancelar)
    finally:
        buscas_ativas.pop(user_id, None)

    if cancelar.is_set():
        await ctx.send("🛑 Busca cancelada pelo usuário.")


def _linhas_tiers(tiers, limite=8) -> str:
    """Formata os ingressos de um evento para caber num campo do embed."""
    linhas = []
    for t in tiers[:limite]:
        nome = t.get("nome") or "Ingresso"
        linha = f"• **{nome}** — {t['preco']}"
        extras = [e for e in (t.get("lote"), (t.get("taxa") or "").lstrip("+ ").strip()) if e]
        if extras:
            linha += f"  _({' · '.join(extras)})_"
        linhas.append(linha)
    if len(tiers) > limite:
        linhas.append(f"… e mais {len(tiers) - limite} opção(ões)")
    texto = "\n".join(linhas)
    return texto[:1020] + "…" if len(texto) > 1024 else texto


@bot.command(name='recentes')
async def recentes(ctx, *, args: str = None):
    """Eventos dos próximos dias, já com ingressos, preços e média.

    Uso:
      !recentes Itajaí            → eventos da cidade nos próximos 4 dias
      !recentes Viva Beach Club   → filtra por casa/festa
      !recentes viva              → o mesmo, por pedaço do nome
    """
    if CANAL_ID and ctx.channel.id != CANAL_ID:
        await ctx.send("⚠️ Este comando só pode ser usado no canal designado.")
        return

    if not args or not args.strip():
        await ctx.send(
            "ℹ️ O `!recentes` precisa de uma cidade ou casa.\n"
            "Ex: `!recentes Itajaí` · `!recentes Viva Beach Club`\n"
            "Use `!cidades` para ver as cidades disponíveis."
        )
        return

    user_id = ctx.author.id
    if user_id in buscas_ativas:
        await ctx.send("⚠️ Você já tem uma busca em andamento. Use `!parar` antes de iniciar outra.")
        return
    if len(buscas_ativas) >= MAX_BUSCAS_SIMULTANEAS:
        await ctx.send(f"⚠️ Limite de {MAX_BUSCAS_SIMULTANEAS} buscas simultâneas atingido. Aguarde uma terminar.")
        return

    modo, lista, tokens, casas_conhecidas = classificar_alvo(args)
    alvo = args.strip()
    hoje = date.today()
    ate = fim_da_janela(hoje, JANELA_DIAS)
    periodo = f"{hoje.strftime('%d/%m')} a {ate.strftime('%d/%m')}"

    if modo == "casa":
        await ctx.send(
            f"⏰ **{' · '.join(casas_conhecidas)}** fica em **{', '.join(lista)}** — "
            f"buscando só lá, entre **{periodo}**."
        )
    elif modo == "casa_ampla":
        await ctx.send(
            f"⏰ Procurando eventos de **{alvo}** entre **{periodo}**...\n"
            "_Essa casa não está no meu mapa, então vou varrer todas as cidades — pode demorar._"
        )
    else:
        await ctx.send(f"⏰ Procurando eventos em **{', '.join(lista)}** entre **{periodo}**...")

    cancelar = asyncio.Event()
    buscas_ativas[user_id] = cancelar
    driver = criar_driver()

    try:
        eventos_todos = await coletar_eventos(lista, driver, cancelar)
        if cancelar.is_set():
            await ctx.send("🛑 Busca cancelada pelo usuário.")
            return

        # Filtra por casa (quando aplicável) e pela janela de dias
        candidatos = [e for e in eventos_todos if evento_casa_match(e, tokens)]
        na_janela = []
        sem_data = 0
        for ev in candidatos:
            d = parse_data_evento(ev["data_texto"], hoje=hoje)
            if d is None:
                sem_data += 1
                continue
            if dentro_da_janela(d, hoje, JANELA_DIAS):
                ev["data"] = d
                na_janela.append(ev)
        na_janela.sort(key=lambda e: e["data"])

        if not na_janela:
            extra = f" ({sem_data} sem data legível foram ignorados)" if sem_data else ""
            await ctx.send(
                f"😴 Nenhum evento de **{alvo}** entre **{periodo}**.{extra}\n"
                f"_Achei {len(candidatos)} evento(s) no total, mas fora dessa janela de {JANELA_DIAS} dias._"
            )
            return

        await ctx.send(
            f"🎯 **{len(na_janela)}** evento(s) entre {periodo}. Buscando ingressos e preços..."
        )

        # Busca lote/preço de cada evento (limitado, pois abre uma página por evento)
        tiers_por_evento = []
        analisados = 0
        for ev in na_janela:
            if cancelar.is_set():
                break

            tiers = []
            if ev["link"] and analisados < MAX_DETALHES_RECENTES:
                try:
                    resetar_driver(driver)
                    dados = await extrair_detalhes(ev["link"], driver, cancelar)
                    tiers = dados.get("tiers", [])
                    analisados += 1
                except Exception as e:
                    logger.warning(f"!recentes: falha ao ler preços de {ev['link']}: {e}")

            if tiers:
                tiers_por_evento.append(tiers)

            embed = ev["embed"]
            embed.add_field(
                name="📅 Quando",
                value=formatar_data_br(ev["data"]),
                inline=False,
            )
            if tiers:
                embed.add_field(name="🎫 Ingressos", value=_linhas_tiers(tiers), inline=False)
            elif analisados >= MAX_DETALHES_RECENTES:
                embed.add_field(
                    name="🎫 Ingressos",
                    value=f"_Use `!detalhes {ev['link']}` para ver os preços._"[:1024],
                    inline=False,
                )
            else:
                embed.add_field(
                    name="🎫 Ingressos",
                    value="_Não consegui ler os preços (vendas fechadas ou exigem login)._",
                    inline=False,
                )
            await ctx.send(embed=embed)

        if cancelar.is_set():
            await ctx.send("🛑 Busca cancelada pelo usuário.")
            return

        # ── Resumo com a média de preços ───────────────────────────────
        stats = resumo_precos(tiers_por_evento)
        linhas = [
            f"🗓️ **Período:** {periodo} ({JANELA_DIAS} dias)",
            f"🎉 **Eventos:** {len(na_janela)}",
        ]
        if stats:
            linhas += [
                f"🎫 **Ingressos analisados:** {stats['quantidade']}",
                f"💰 **Preço médio:** {formatar_preco(stats['media'])}",
                f"🔻 **Mais barato:** {formatar_preco(stats['minimo'])}",
                f"🔺 **Mais caro:** {formatar_preco(stats['maximo'])}",
            ]
        else:
            linhas.append("💰 _Não consegui ler preços em nenhum dos eventos._")
        if len(na_janela) > MAX_DETALHES_RECENTES:
            linhas.append(
                f"\n_Preços lidos dos {MAX_DETALHES_RECENTES} primeiros eventos "
                f"(use `!detalhes <link>` para os demais)._"
            )

        embed_resumo = discord.Embed(
            title=f"📊 Resumo — {alvo}",
            description="\n".join(linhas),
            color=0xFFD700,
        )
        embed_resumo.set_footer(text="Média calculada sobre todos os lotes/setores encontrados")
        await ctx.send(embed=embed_resumo)

    except Exception as e:
        logger.error(f"Erro no !recentes ({alvo}): {e}")
        await ctx.send(f"❌ Erro ao buscar eventos recentes: {e}")
    finally:
        driver.quit()
        buscas_ativas.pop(user_id, None)


@bot.command(name='parar', aliases=['cancelar'])
async def parar(ctx):
    """Cancela a busca em andamento do usuário."""
    user_id = ctx.author.id

    if user_id not in buscas_ativas:
        await ctx.send("ℹ️ Você não tem nenhuma busca em andamento.")
        return

    buscas_ativas[user_id].set()
    await ctx.send("🛑 Cancelamento solicitado. Aguarde a operação ser interrompida...")


@bot.command(name='eventos')
async def eventos(ctx, *, args: str = None):
    """Alias para o comando buscar"""
    await buscar(ctx, args=args)


def _site_do_link(link: str) -> str | None:
    """Retorna o nome do site se o domínio do link for permitido, senão None."""
    try:
        host = urllib.parse.urlparse(link).netloc.lower()
    except Exception:
        return None
    host = host.split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    for nome, dominio in SITES:
        if host == dominio or host.endswith("." + dominio) or host == "www." + dominio:
            return nome
    return None


@bot.command(name='detalhes')
async def detalhes(ctx, *, link: str = None):
    """Mostra lotes, setores e preços de um ingresso.

    Uso: !detalhes <link do ingresso>
    (o link é o mesmo enviado pela automação nos embeds)
    """
    if CANAL_ID and ctx.channel.id != CANAL_ID:
        await ctx.send("⚠️ Este comando só pode ser usado no canal designado.")
        return

    if not link or not link.strip():
        await ctx.send("ℹ️ Uso: `!detalhes <link do ingresso>` — cole o link enviado pela automação.")
        return

    link = link.strip().strip("<>")
    if not re.match(r"^https?://", link, re.IGNORECASE):
        await ctx.send("⚠️ Envie um link válido começando com `http`.")
        return

    site_nome = _site_do_link(link)
    if not site_nome:
        dominios = ", ".join(sorted(DOMINIOS_PERMITIDOS))
        await ctx.send(f"⚠️ Só aceito links dos sites consultados pela automação:\n{dominios}")
        return

    await ctx.send(f"🔎 Buscando lotes e preços em **{site_nome}**...")

    driver = criar_driver()
    cancelar = asyncio.Event()
    try:
        dados = await extrair_detalhes(link, driver, cancelar)
    except Exception as e:
        logger.error(f"Erro no !detalhes ({link}): {e}")
        await ctx.send("❌ Não consegui abrir esse link ou ler os ingressos.")
        return
    finally:
        driver.quit()

    tiers = dados.get("tiers", [])
    if not tiers:
        await ctx.send(
            "⚠️ Não encontrei lotes/preços nessa página. "
            "Pode ser que as vendas ainda não abriram, esgotaram, ou exigem login."
        )
        return

    titulo = dados.get("titulo") or "Ingresso"
    linhas = []
    for t in tiers[:30]:
        nome = t["nome"] or "Ingresso"
        linha = f"🎫 **{nome}** — {t['preco']}"
        extras = []
        if t["lote"]:
            extras.append(t["lote"])
        if t["taxa"]:
            extras.append(t["taxa"].lstrip("+ ").strip())
        if extras:
            linha += f"  ·  _{' · '.join(extras)}_"
        linhas.append(linha)

    descricao = "\n".join(linhas)
    if len(descricao) > 4000:
        descricao = descricao[:4000] + "\n… (lista truncada)"

    embed = discord.Embed(
        title=f"🎟️ {titulo}"[:256],
        description=descricao,
        color=0xFFD700,
        url=link,
    )
    rodape = f"{site_nome} · {len(tiers)} opç" + ("ões" if len(tiers) != 1 else "ão")
    embed.set_footer(text=rodape)
    await ctx.send(embed=embed)


@bot.command(name='cidades')
async def listar_cidades(ctx):
    """Mostra as cidades disponíveis para busca."""
    embed = discord.Embed(
        title="📍 Cidades Disponíveis",
        description="\n".join(f"• {c}" for c in cidades),
        color=0x00ff00
    )
    embed.set_footer(text="Use !buscar <cidade> ou !buscar <cidade1>;<cidade2>")
    await ctx.send(embed=embed)


@bot.command(name='sites')
async def listar_sites(ctx):
    """Mostra os sites de ingressos consultados."""
    embed = discord.Embed(
        title="🌐 Sites Consultados",
        description="\n".join(f"✅ **{nome}** — {url}" for nome, url in SITES),
        color=0x5865F2
    )
    embed.set_footer(text=f"{len(SITES)} sites ativos")
    await ctx.send(embed=embed)


@bot.command(name='ajuda')
async def ajuda(ctx):
    """Mostra os comandos disponíveis"""
    embed = discord.Embed(
        title="📋 Comandos Disponíveis",
        description="Lista de comandos do bot de eventos",
        color=0x00ff00
    )
    embed.add_field(name="!buscar", value="Busca eventos nas cidades padrão", inline=False)
    embed.add_field(name="!buscar <cidade>", value="Busca em uma cidade específica\nEx: `!buscar Florianópolis`", inline=False)
    embed.add_field(name="!buscar <cidade1>;<cidade2>", value="Busca em múltiplas cidades\nEx: `!buscar Blumenau;Itajaí`", inline=False)
    embed.add_field(name="!buscar <casa/festa>", value="Busca por nome da casa (aceita parte do nome)\nEx: `!buscar Viva Beach Club` ou só `!buscar viva`", inline=False)
    embed.add_field(name="!eventos", value="Mesmo que !buscar", inline=False)
    embed.add_field(
        name="!recentes <cidade/casa>",
        value=(
            f"Eventos dos próximos **{JANELA_DIAS} dias**, já com ingressos, preços e média\n"
            "Ex: `!recentes Itajaí` · `!recentes viva`"
        ),
        inline=False,
    )
    embed.add_field(name="!detalhes <link>", value="Mostra lotes, setores e preços de um ingresso\nEx: `!detalhes <link enviado pela automação>`", inline=False)
    embed.add_field(name="!cidades", value="Lista as cidades disponíveis para busca", inline=False)
    embed.add_field(name="!sites", value="Lista os sites de ingressos consultados", inline=False)
    embed.add_field(name="!parar", value="Cancela a busca em andamento (também: `!cancelar`)", inline=False)
    embed.add_field(name="!ajuda", value="Mostra esta mensagem", inline=False)
    await ctx.send(embed=embed)


if __name__ == "__main__":
    if not BOT_TOKEN:
        print("❌ Configure o BOT_TOKEN no arquivo .env antes de executar!")
        print("💡 Copie o .env.example para .env e adicione suas credenciais")
    elif CANAL_ID == 0:
        print("⚠️ CANAL_ID não configurado no .env, mas o bot vai iniciar")
        bot.run(BOT_TOKEN)
    else:
        bot.run(BOT_TOKEN)
