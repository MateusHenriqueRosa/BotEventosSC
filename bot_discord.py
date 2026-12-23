import asyncio
import logging
import os
import re
from dataclasses import dataclass, field, replace

import discord
from discord.ext import commands
from dotenv import load_dotenv

from scrapers import (
    JANELA_DIAS,
    SITE_POR_NOME,
    SITES,
    Evento,
    Resultado,
    buscar_precos,
    canonizar_cidade,
    casa_match,
    cidades_da_casa,
    coletar,
    dentro_da_janela,
    eh_cidade,
    fim_da_janela,
    formatar_preco,
    hoje_br,
    montar_embed,
    nomes_das_casas,
    resumo_precos,
    site_do_link,
    tokens_casa,
)

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bot_eventos")

BOT_TOKEN = os.getenv("BOT_TOKEN")
try:
    CANAL_ID = int(os.getenv("CANAL_ID", "0").strip())
except ValueError:
    CANAL_ID = 0
MAX_BUSCAS_SIMULTANEAS = 2
# Páginas abertas no Chrome por !recentes para ler preço. Os sites que
# entregam o preço no HTML não contam: são lidos todos, em paralelo.
MAX_DETALHES_RECENTES = 12

cidades = ["Florianópolis", "Brusque", "Blumenau", "Balneário Camboriú", "Camboriú", "Itapema", "Porto Belo", "Itajaí"]

buscas_ativas: dict[int, asyncio.Event] = {}

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix='!', intents=intents)


# ── O que o usuário pediu ──────────────────────────────────────────────────
@dataclass
class Alvo:
    """O argumento do comando, já interpretado.

    `grupos` tem uma lista de tokens por casa digitada; o evento precisa casar
    com UMA delas ("viva;surreal" traz as duas casas). Vazio = sem filtro.
    """
    modo: str                      # padrao | cidade | casa | casa_ampla
    cidades: list[str]
    grupos: list[list[str]] = field(default_factory=list)
    casas: list[str] = field(default_factory=list)

    def aceita(self, ev: Evento) -> bool:
        return not self.grupos or any(
            casa_match(ev.nome, g) or casa_match(ev.local, g) for g in self.grupos
        )

    def descricao(self) -> str:
        nomes = " · ".join(self.casas[:5])
        return f"{nomes} e mais {len(self.casas) - 5}" if len(self.casas) > 5 else nomes


def classificar_alvo(args: str | None) -> Alvo:
    """Separa cidades de casas no que foi digitado (itens divididos por ';').

      "padrao"     -> sem argumento: todas as cidades padrão
      "cidade"     -> só cidades conhecidas
      "casa"       -> casa do mapa (casas.json), ou casa + cidade explícita
      "casa_ampla" -> casa desconhecida: procura em todas as cidades
    """
    itens = [i.strip() for i in (args or "").split(";") if i.strip()]
    if not itens:
        return Alvo("padrao", list(cidades))

    pedidas = [canonizar_cidade(i) for i in itens if eh_cidade(i)]
    casas = [i for i in itens if not eh_cidade(i)]
    if not casas:
        return Alvo("cidade", list(dict.fromkeys(pedidas)))

    grupos = [g for g in map(tokens_casa, casas) if g]
    if pedidas:                                   # "Itajaí;viva": o usuário já disse onde
        return Alvo("casa", list(dict.fromkeys(pedidas)), grupos, casas)

    onde = [cidades_da_casa(c) for c in casas]
    if not all(onde):
        return Alvo("casa_ampla", list(cidades), grupos)
    nomes = [n for c in casas for n in nomes_das_casas(c)]
    return Alvo("casa", list(dict.fromkeys(c for cs in onde for c in cs)), grupos, nomes)


# ── Envio ──────────────────────────────────────────────────────────────────
MAX_EMBEDS_POR_MENSAGEM = 10       # limites do Discord
MAX_CARACTERES_POR_MENSAGEM = 5800


async def enviar_embeds(destino, embeds):
    """Agrupa os embeds em poucas mensagens.

    O Discord segura quem manda mais de ~5 mensagens em 5 segundos: um evento
    por mensagem fazia 90 eventos levarem mais de um minuto só para aparecer.
    """
    lote, tamanho = [], 0
    for e in embeds:
        # Dois embeds com a mesma URL na mesma mensagem viram um só no Discord
        repetido = e.url and any(e.url == outro.url for outro in lote)
        if lote and (len(lote) == MAX_EMBEDS_POR_MENSAGEM or tamanho + len(e) > MAX_CARACTERES_POR_MENSAGEM or repetido):
            await destino.send(embeds=lote)
            lote, tamanho = [], 0
        lote.append(e)
        tamanho += len(e)
    if lote:
        await destino.send(embeds=lote)


def embed_do_evento(ev: Evento) -> discord.Embed:
    site = SITE_POR_NOME[ev.site]
    return montar_embed(ev, site.emoji, site.cor)


def embed_resumo_sites(r: Resultado) -> discord.Embed:
    contagem = r.por_site()
    linhas = []
    for nome, _ in SITES:
        if nome in r.erros:
            linhas.append(f"❌ **{nome}:** {r.erros[nome]}")
        elif contagem.get(nome):
            linhas.append(f"✅ **{nome}:** {contagem[nome]}")
        else:
            linhas.append(f"➖ **{nome}:** 0")
    embed = discord.Embed(title="📊 Resumo por Site", description="\n".join(linhas), color=0x00FF00)
    embed.set_footer(text=f"{len(r.eventos)} eventos em {r.segundos:.0f}s · evento repetido conta no primeiro site")
    return embed


# ── Controle de busca ──────────────────────────────────────────────────────
async def canal_errado(ctx) -> bool:
    if CANAL_ID and ctx.channel.id != CANAL_ID:
        await ctx.send("⚠️ Este comando só pode ser usado no canal designado.")
        return True
    return False


async def executar_busca(ctx, trabalho):
    """Reserva a vaga do usuário, roda `trabalho(cancelar)` e sempre libera.

    A liberação fica no finally de propósito: se algo falhar no caminho, o
    usuário não pode ficar preso em "já tem uma busca em andamento".
    """
    user_id = ctx.author.id
    if user_id in buscas_ativas:
        await ctx.send("⚠️ Você já tem uma busca em andamento. Use `!parar` para cancelá-la antes de iniciar outra.")
        return
    if len(buscas_ativas) >= MAX_BUSCAS_SIMULTANEAS:
        await ctx.send(f"⚠️ Limite de {MAX_BUSCAS_SIMULTANEAS} buscas simultâneas atingido. Aguarde uma busca terminar.")
        return

    cancelar = buscas_ativas[user_id] = asyncio.Event()
    try:
        await trabalho(cancelar)
    except Exception as e:
        logger.exception("Erro na busca")
        await ctx.send(f"❌ Erro na busca: {e}"[:1900])
    finally:
        buscas_ativas.pop(user_id, None)
    if cancelar.is_set():
        await ctx.send("🛑 Busca cancelada pelo usuário.")


async def coletar_alvo(ctx, alvo: Alvo, cancelar) -> tuple[Resultado, list[Evento]]:
    """Coleta e filtra. Se a casa não apareceu na cidade do mapa, procura nas
    outras antes de dizer que não achou — o mapa acelera, mas não limita."""
    r = await coletar(alvo.cidades, cancelar)
    achados = [ev for ev in r.eventos if alvo.aceita(ev)]
    if not achados and alvo.modo == "casa" and alvo.cidades != cidades and not cancelar.is_set():
        await ctx.send(f"🔎 Nada em **{', '.join(alvo.cidades)}**; conferindo as outras cidades...")
        r = await coletar(cidades, cancelar)
        achados = [ev for ev in r.eventos if alvo.aceita(ev)]
    return r, achados


@bot.event
async def on_ready():
    print(f'✅ Bot conectado como {bot.user}')
    print(f'ID: {bot.user.id}')
    print('------')


@bot.command(name='buscar', aliases=['eventos'])
async def buscar(ctx, *, args: str = None):
    """Busca eventos.

    Uso:
      !buscar                    → cidades padrão
      !buscar Blumenau           → cidade específica
      !buscar Blumenau;Itajaí    → múltiplas cidades
      !buscar Viva Beach Club    → por casa/festa (aceita parte do nome: "viva")
      !buscar viva;surreal       → várias casas
    """
    if await canal_errado(ctx):
        return
    alvo = classificar_alvo(args)

    async def trabalho(cancelar):
        if alvo.modo == "casa":
            await ctx.send(f"🚀 Procurando **{alvo.descricao()}** em **{', '.join(alvo.cidades)}**...")
        elif alvo.modo == "casa_ampla":
            await ctx.send(f"🚀 Procurando **{args.strip()}** em todas as cidades..."[:1900])
        else:
            await ctx.send(f"🚀 Buscando em **{', '.join(alvo.cidades)}** — {len(SITES)} sites de uma vez...")

        r, achados = await coletar_alvo(ctx, alvo, cancelar)
        if cancelar.is_set():
            return
        if achados:
            await enviar_embeds(ctx, [embed_do_evento(ev) for ev in achados])
            await ctx.send(f"✅ **{len(achados)}** evento(s), em ordem de data.")
        elif alvo.grupos:
            await ctx.send(
                f"😕 Não encontrei eventos de **{args.strip()}**. Pode não ter nada à venda agora, "
                "ou tente um pedaço menor do nome, ex: `!buscar viva`."[:1900]
            )
        else:
            await ctx.send(f"😕 Nenhum evento encontrado em **{', '.join(alvo.cidades)}**.")
        if r.erros or not alvo.grupos:
            await ctx.send(embed=embed_resumo_sites(r))

    await executar_busca(ctx, trabalho)


def _linhas_tiers(tiers, limite=8, tamanho=1024) -> str:
    """Lista os ingressos sem passar do limite, cortando só entre linhas."""
    linhas = []
    for t in tiers[:limite]:
        linha = f"• **{t.get('nome') or 'Ingresso'}** — {t['preco']}"
        extras = [e for e in (t.get("lote"), (t.get("taxa") or "").lstrip("+ ").strip()) if e]
        if extras:
            linha += f"  _({' · '.join(extras)})_"
        if sum(map(len, linhas)) + len(linhas) + len(linha) > tamanho - 40:
            break
        linhas.append(linha)
    if len(tiers) > len(linhas):
        linhas.append(f"… e mais {len(tiers) - len(linhas)} opção(ões)")
    return "\n".join(linhas)


@bot.command(name='recentes')
async def recentes(ctx, *, args: str = None):
    """Eventos dos próximos dias, já com ingressos, preços e média.

    Uso:
      !recentes Itajaí            → eventos da cidade nos próximos 4 dias
      !recentes viva              → filtra por casa/festa (aceita parte do nome)
    """
    if await canal_errado(ctx):
        return
    alvo = classificar_alvo(args)
    if alvo.modo == "padrao":
        await ctx.send(
            "ℹ️ O `!recentes` precisa de uma cidade ou casa.\n"
            "Ex: `!recentes Itajaí` · `!recentes Viva Beach Club`\n"
            "Use `!cidades` para ver as cidades disponíveis."
        )
        return

    pedido = args.strip()[:200]
    hoje = hoje_br()
    periodo = f"{hoje:%d/%m} a {fim_da_janela(hoje):%d/%m}"

    async def trabalho(cancelar):
        onde = "todas as cidades" if alvo.modo == "casa_ampla" else ", ".join(alvo.cidades)
        quem = f"**{alvo.descricao() or pedido}** em " if alvo.grupos else ""
        await ctx.send(f"⏰ Procurando {quem}**{onde}**, de **{periodo}**...")

        r, achados = await coletar_alvo(ctx, alvo, cancelar)
        if cancelar.is_set():
            return
        proximos = [ev for ev in achados if dentro_da_janela(ev.data, hoje, fim=ev.data_fim)]
        if not proximos:
            depois = next((ev for ev in achados if ev.data), None)
            dica = f"\n_O próximo é **{depois.nome}**, {depois.quando()}._" if depois else ""
            await ctx.send(f"😴 Nenhum evento de **{pedido}** de **{periodo}**.{dica}"[:1900])
            if r.erros:
                await ctx.send(embed=embed_resumo_sites(r))
            return

        await ctx.send(f"🎯 **{len(proximos)}** evento(s). Lendo ingressos e preços...")
        precos = await buscar_precos([ev.link for ev in proximos], cancelar, MAX_DETALHES_RECENTES)
        if cancelar.is_set():
            return

        embeds, tiers_por_evento, sem_leitura = [], [], 0
        for ev in proximos:
            tiers = precos.get(ev.link)
            if not tiers and ev.preco_min:        # o site só mostra o menor preço
                tiers = [{"nome": "Menor preço", "preco": formatar_preco(ev.preco_min)}]
            if tiers:
                tiers_por_evento.append(tiers)
                texto = _linhas_tiers(tiers)
            elif ev.link and ev.link not in precos:
                sem_leitura += 1
                texto = f"_Use `!detalhes {ev.link}` para ver os preços._"
            else:
                texto = "_Não consegui ler os preços (vendas fechadas ou exigem login)._"
            # O "a partir de" do card sai: a lista de ingressos já diz tudo
            embed = embed_do_evento(replace(ev, preco_min=None))
            embed.insert_field_at(0, name="🎫 Ingressos", value=texto[:1024], inline=False)
            embeds.append(embed)
        await enviar_embeds(ctx, embeds)

        linhas = [
            f"🗓️ **Período:** {periodo} ({JANELA_DIAS} dias)",
            f"🎉 **Eventos:** {len(proximos)}",
        ]
        stats = resumo_precos(tiers_por_evento)
        if stats:
            linhas += [
                f"🎫 **Ingressos analisados:** {stats['quantidade']}",
                f"💰 **Preço médio:** {formatar_preco(stats['media'])}",
                f"🔻 **Mais barato:** {formatar_preco(stats['minimo'])}",
                f"🔺 **Mais caro:** {formatar_preco(stats['maximo'])}",
            ]
        else:
            linhas.append("💰 _Não consegui ler preços em nenhum dos eventos._")
        if sem_leitura:
            linhas.append(f"\n_{sem_leitura} evento(s) ficaram sem leitura de preço para não demorar._")
        if r.erros:
            linhas.append(f"\n❌ _Fora do ar agora: {', '.join(r.erros)}._")

        resumo = discord.Embed(title=f"📊 Resumo — {pedido}"[:256], description="\n".join(linhas), color=0xFFD700)
        resumo.set_footer(text="Média calculada sobre todos os lotes/setores encontrados")
        await ctx.send(embed=resumo)

    await executar_busca(ctx, trabalho)


@bot.command(name='parar', aliases=['cancelar'])
async def parar(ctx):
    """Cancela a busca em andamento do usuário."""
    cancelar = buscas_ativas.get(ctx.author.id)
    if cancelar is None:
        await ctx.send("ℹ️ Você não tem nenhuma busca em andamento.")
        return
    cancelar.set()
    await ctx.send("🛑 Cancelando...")


@bot.command(name='detalhes')
async def detalhes(ctx, *, link: str = None):
    """Mostra lotes, setores e preços de um ingresso.

    Uso: !detalhes <link do ingresso>
    (o link é o mesmo enviado pela automação nos embeds)
    """
    if await canal_errado(ctx):
        return
    link = (link or "").strip().strip("<>")
    if not link:
        await ctx.send("ℹ️ Uso: `!detalhes <link do ingresso>` — cole o link enviado pela automação.")
        return
    if not re.match(r"https?://\S+$", link, re.IGNORECASE):
        await ctx.send("⚠️ Envie um link válido começando com `http`.")
        return
    site = site_do_link(link)
    if not site:
        dominios = ", ".join(sorted(d for _, d in SITES))
        await ctx.send(f"⚠️ Só aceito links dos sites consultados pela automação:\n{dominios}")
        return

    async def trabalho(cancelar):
        await ctx.send(f"🔎 Buscando lotes e preços em **{site}**...")
        tiers = (await buscar_precos([link], cancelar)).get(link)
        if cancelar.is_set():
            return
        if not tiers:
            await ctx.send(
                "⚠️ Não encontrei lotes/preços nessa página. "
                "Pode ser que as vendas ainda não abriram, esgotaram, ou exigem login."
            )
            return
        embed = discord.Embed(
            title=f"🎟️ Ingressos — {site}", description=_linhas_tiers(tiers, limite=40, tamanho=4000),
            color=0xFFD700, url=link,
        )
        embed.set_footer(text=f"{len(tiers)} " + ("opção" if len(tiers) == 1 else "opções"))
        await ctx.send(embed=embed)

    await executar_busca(ctx, trabalho)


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
        description="\n".join(f"{SITE_POR_NOME[nome].emoji} **{nome}** — {url}" for nome, url in SITES),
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
    embed.add_field(name="!buscar <casa/festa>", value="Busca por nome da casa (aceita parte do nome e mais de uma)\nEx: `!buscar viva` · `!buscar viva;surreal`", inline=False)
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
