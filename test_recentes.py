"""Testes da lógica do bot, sem rede e sem Discord.

Cobre: busca por casa, cidade vs casa, filtros, eventos repetidos, preços,
envio em lote e o controle de busca (cancelar, falhar sem travar o usuário).
Sai com código 1 se algo falhar.
"""
import asyncio
import sys
from datetime import timedelta
from unittest import mock

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import discord  # noqa: E402

import bot_discord as bot  # noqa: E402
from scrapers import agregador, detalhes  # noqa: E402
from scrapers.casas import cidades_da_casa, ja_mapeada, serve_de_nome  # noqa: E402
from scrapers.datas import hoje_br  # noqa: E402
from scrapers.evento import Evento, montar_embed  # noqa: E402
from scrapers.helpers import (  # noqa: E402
    canonizar_cidade, casa_match, formatar_preco, nao_e_evento, preco_para_float, titulo_bloqueado, tokens_casa,
)

falhas = 0
AMANHA = hoje_br() + timedelta(days=1)
BC = "Balneário Camboriú"


def checar(rotulo, obtido, esperado):
    global falhas
    falhas += obtido != esperado
    print(f"  {'OK    ' if obtido == esperado else 'FALHOU'} {rotulo:58} -> {obtido!r}"
          + ("" if obtido == esperado else f"   (esperado {esperado!r})"))


def ev(nome, site="Sympla", **kw):
    kw.setdefault("cidade", "Itajaí")
    kw.setdefault("data", AMANHA)
    return Evento(nome=nome, site=site, **kw)


print("=== CASA: o usuário digita um pedaço do nome ===")
for termo, alvo, esperado in [
    ("viva", "Viva Beach Club", True), ("VIVA", "viva beach club", True),
    ("viva", "VIVA RASA COM JONATAS FELIPE", True), ("green", "Greenvalley", True),
    ("hike", "Hike Brava Beach Club", True), ("viva", "Conviva Bar", False),
    ("beach club", "Posh Club", False),
]:
    checar(f"{termo!r} em {alvo!r}", casa_match(alvo, tokens_casa(termo)), esperado)

print("\n=== CIDADE ===")
for bruto, esperado in [
    ("Itajai", "Itajaí"), ("ITAJAI/SC", "Itajaí"), ("Itajaí - SC", "Itajaí"), ("praia brava", "Itajaí"),
    ("BALNEARIO CAMBORIU/SC", BC), ("Balneário Camboriú • SC", BC), ("bc", BC), ("CAMBORIU/SC", "Camboriú"),
    ("Penha", "Penha"),
]:
    checar(f"canonizar_cidade({bruto!r})", canonizar_cidade(bruto), esperado)

print("\n=== O QUE O USUÁRIO PEDIU ===")
for args, modo, onde in [
    (None, "padrao", bot.cidades), ("Itajai", "cidade", ["Itajaí"]),
    ("Blumenau;Itajaí", "cidade", ["Blumenau", "Itajaí"]), ("viva", "casa", ["Itajaí"]),
    ("greenvalley", "casa", ["Camboriú"]), ("pista clube", "casa", [BC]), ("shed", "casa", [BC]),
    ("viva;surreal", "casa", ["Itajaí", "Camboriú"]), ("Brusque;viva", "casa", ["Brusque"]),
    ("casa que nao existe", "casa_ampla", bot.cidades),
]:
    a = bot.classificar_alvo(args)
    checar(f"!buscar {args or ''}", (a.modo, a.cidades), (modo, onde))

duas = bot.classificar_alvo("viva;surreal")
checar("'viva;surreal' aceita evento do Viva", duas.aceita(ev("MC PH", local="VIVA BEACH CLUB")), True)
checar("'viva;surreal' aceita evento do Surreal", duas.aceita(ev("Festival", local="Surreal Park")), True)
checar("'viva;surreal' recusa outra casa", duas.aceita(ev("Festa", local="Posh Club")), False)

print("\n=== FILTRO DE TÍTULO (nunca pelo local) ===")
for titulo, esperado in [
    ("Rodrigo Marques | Stand Up Comedy", True), ("STAND-UP com Whindersson", True), ("Espetáculo Teatral", True),
    ("Campeonato de Fisiculturismo", True), ("IFBB Body Building Pro", True), ("HOUSE MAG FESTIVAL", False),
]:
    checar(titulo, titulo_bloqueado(titulo), esperado)
checar("festa no 'Teatro X' passa", titulo_bloqueado(ev("Show do Fulano", local="Teatro Bruno Nitz").nome), False)
checar("translado não é festa", nao_e_evento("Fratello Turismo - Translado Greenvalley"), True)
checar("estacionamento não é festa", nao_e_evento("Estacionamento Antecipado | Terraza"), True)

print("\n=== ORGANIZAR: filtra, junta repetido, ordena ===")
lista = agregador.organizar([
    ev("Depois", data=AMANHA + timedelta(days=2)),
    ev("Ontem", data=hoje_br() - timedelta(days=1)),
    ev("Outra cidade", cidade="Curitiba"),
    ev("Stand up do Zé"),
    ev("Viva Beach Club", data=None),
    ev("Antes", hora="22:00"),
    ev("Em BC", cidade=BC),
    ev("Festival em andamento", data=hoje_br() - timedelta(days=1), data_fim=AMANHA),
], ["Itajaí"])
checar("ordem e filtros", [e.nome for e in lista], ["Festival em andamento", "Antes", "Depois", "Viva Beach Club"])

print("\n=== EVENTO REPETIDO EM VÁRIAS FONTES ===")
blue = "https://www.blueticket.com.br/evento/42305/baile-da-gaiola"
juntos = agregador.remover_repetidos([
    ev("Baile da Gaiola 1007", "Blueticket", link=blue, cidade=BC),
    ev('1007 BC faz o "Baile da Gaiola"', "Roteiro BC", link=blue + "?c=ROTEIROBC", cidade=BC,
       guia=True, hora="23:00", preco_min=99.0),
])
checar("mesmo ID, link com cupom", len(juntos), 1)
checar("fica a bilheteria, com hora e preço do guia", (juntos[0].site, juntos[0].hora, juntos[0].preco_min),
       ("Blueticket", "23:00", 99.0))
checar("Panda Bar é a GYT", len(agregador.remover_repetidos([
    ev("Panda Retrô", "GYT", link="https://gyt.com.br/e/panda-retro"),
    ev("DJs fazem flashback", "Roteiro BC", link="https://www.pandabar.com.br/e/panda-retro?cupom=X", guia=True)])), 1)
checar("mesmo nome, cidade e dia em dois sites", len(agregador.remover_repetidos([
    ev("PLAYA NEW YEAR 2027", "Ingresso Nacional", link="https://www.ingressonacional.com.br/evento/1/x"),
    ev("Playa New Year 2027", "Ingresse", link="https://www.ingresse.com/playa/")])), 1)
checar("guia com link da casa: mesmo artista, casa e dia", len(agregador.remover_repetidos([
    ev("RODRIGO DA CN", "Ingresso Nacional", local="VIVA BEACH CLUB", link="https://www.ingressonacional.com.br/evento/9/x"),
    ev("Rodrigo da CN toca no Viva", "Roteiro BC", local="Viva Beach Club", guia=True,
       link="https://www.ingressonacional.com.br/vivabeachclub")])), 1)
checar("mesma casa e dia, festas diferentes: ficam as duas", len(agregador.remover_repetidos([
    ev("Panda Retrô", "GYT", local="Panda Bar", link="https://gyt.com.br/e/a"),
    ev("Funk 150 BPM", "GYT", local="Panda Bar", link="https://gyt.com.br/e/b")])), 2)
checar("mesma festa em dias diferentes: ficam as duas", len(agregador.remover_repetidos([
    ev("Nosso Domingo", link="https://x.com/1"),
    ev("Nosso Domingo", link="https://x.com/2", data=AMANHA + timedelta(days=7))])), 2)

print("\n=== LINKS ACEITOS NO !detalhes ===")
for link, esperado in [
    (blue, "Blueticket"), ("https://www.ingresse.com/27-dez/", "Ingresse"),
    ("https://app.peoplepass.com.br/loja/shedclub/producer/1104/evento/4394/sobre", "PeoplePass"),
    ("https://blueticket.com.br.golpe.com/x", None), ("https://golpe.com/?u=blueticket.com.br", None),
    ("https://blueticket.com.br@golpe.com/", None), ("http://127.0.0.1/", None),
]:
    checar(link[:56], agregador.site_do_link(link), esperado)

print("\n=== PREÇOS ===")
for txt, esperado in [("R$ 70,00", 70.0), ("R$ 1.234,56", 1234.56), ("R$ 1234,56", 1234.56), ("grátis", None)]:
    checar(f"preco_para_float({txt!r})", preco_para_float(txt), esperado)
checar("formatar_preco(1234.56)", formatar_preco(1234.56), "R$ 1.234,56")
stats = detalhes.resumo_precos([[{"preco": "R$ 70,00"}, {"preco": "R$ 140,00"}], [{"preco": "R$ 90,00"}], []])
checar("média, mínimo e máximo", (round(stats["media"], 2), stats["minimo"], stats["maximo"]), (100.0, 70.0, 140.0))

gyt = """<div class="lote-card"><div class="lote-title">Ingresso Feminino</div><div class="lote-subtitle">5º Lote</div>
<div class="tipo-row"><div class="tipo-nome">Ingresso</div><div>R$</div><div class="tipo-preco-valor">120,00</div>
<div class="tipo-preco-taxa">+ R$ 12,00 de taxa de serviço</div></div></div>
<div class="lote-card"><div class="lote-title">Ingresso Masculino</div><div class="lote-sold">Esgotado</div></div>"""
checar("GYT: lote, preço e taxa; esgotado fica fora", detalhes.tiers_do_html(gyt, "gyt.com.br"),
       [{"nome": "Ingresso Feminino", "preco": "R$ 120,00", "lote": "5º Lote", "taxa": "+ R$ 12,00 taxa", "resumo": False}])
ingresse = ("MEIA ENTRADA\ndom, 27/12/26 às 21h00\n6º LOTE\nR$\xa0160,00\n+ taxa de serviço: R$\xa020,80\n0\n"
            "MEIA SOCIAL\ndom, 27/12/26 às 21h00\n6º LOTE\n\nNecessário 1kg de alimento\n\nR$\xa0150,00\n0\n")
checar("Ingresse: Meia Social tem nota antes do preço",
       [(t["nome"], t["preco"], t["lote"]) for t in detalhes._tiers_da_regex(detalhes._INGRESSE, ingresse, "PISTA")],
       [("PISTA - MEIA ENTRADA", "R$ 160,00", "6º LOTE"), ("PISTA - MEIA SOCIAL", "R$ 150,00", "6º LOTE")])
pp = "INGRESSO FEMININO PISTA\nCategoria\nPista\nGênero\nFeminino\nLote\n3\nCompra máxima\n10\nPague R$ 105,00\nno PIX\n"
checar("PeoplePass (Shed)", [(t["nome"], t["preco"], t["lote"]) for t in detalhes._tiers_da_regex(detalhes._PEOPLEPASS, pp)],
       [("INGRESSO FEMININO PISTA", "R$ 105,00", "Lote 3")])
muitos = [{"nome": "Setor com nome bem comprido " * 3, "preco": "R$ 10,00"}] * 8
checar("lista de ingressos cabe no campo do Discord", len(bot._linhas_tiers(muitos)) <= 1024, True)

print("\n=== MAPA DE CASAS ===")
for termo, esperado in [("viva", ["Itajaí"]), ("aura", ["Itajaí"]), ("panda", [BC]), ("casa inexistente", [])]:
    checar(f"cidades_da_casa({termo!r})", cidades_da_casa(termo), esperado)
checar("Don't Tell Mama existe em duas cidades", sorted(cidades_da_casa("dont tell mama")), ["Florianópolis", "Itajaí"])
checar("nome do site mais longo que o do mapa", ja_mapeada("Hike Brava Beach Club Praia Brava", "Itajaí"), True)
checar("mesma casa em outra cidade não conta", ja_mapeada("Viva Beach Club", "Blumenau"), False)
checar("cidade não serve de nome de casa", serve_de_nome("BALNEARIO CAMBORIU"), False)
checar("nome cortado não serve", serve_de_nome("Centro de Convenções de F..."), False)

print("\n=== ENVIO EM LOTE ===")


class Destino:
    def __init__(self):
        self.textos, self.lotes = [], []

    async def send(self, content=None, embed=None, embeds=None):
        self.textos.append(content)
        self.lotes += [embeds] if embeds else []


d = Destino()
asyncio.run(bot.enviar_embeds(d, [montar_embed(ev(f"Festa {i}", link=f"https://x.com/{i}")) for i in range(25)]))
checar("25 eventos em 3 mensagens", [len(x) for x in d.lotes], [10, 10, 5])
d = Destino()
asyncio.run(bot.enviar_embeds(d, [discord.Embed(title="x", description="a" * 3000, url=f"https://x.com/{i}") for i in range(4)]))
checar("respeita 6000 caracteres por mensagem", max(sum(map(len, x)) for x in d.lotes) <= 6000, True)
d = Destino()
asyncio.run(bot.enviar_embeds(d, [discord.Embed(title=t, url="https://x.com/casa") for t in "ab"]))
checar("mesmo link não divide mensagem (o Discord junta)", len(d.lotes), 2)

print("\n=== CONTROLE DE BUSCA ===")


class Ctx(Destino):
    class channel:
        id = bot.CANAL_ID or 1

    class author:
        id = 7


async def falha(*_):
    raise RuntimeError("Chrome não abriu")

ctx = Ctx()
with mock.patch.object(bot, "coletar", falha):
    asyncio.run(bot.recentes.callback(ctx, args="Itajaí"))
checar("busca que falha avisa e libera o usuário", (bool(bot.buscas_ativas), "Chrome não abriu" in ctx.textos[-1]), (False, True))


async def cancelar_no_meio():
    """Um site HTTP preso e um navegador lento: o !parar tem que valer na hora."""
    async def preso(_http, _alvo):
        await asyncio.sleep(30)

    async def navegador(_pedidos, cancelar):
        await cancelar.wait()
        return []
    cancelar, relogio = asyncio.Event(), asyncio.get_running_loop().time
    with mock.patch.object(agregador.sympla, "buscar", preso), \
         mock.patch.object(agregador, "CATALOGO", [agregador.SITE_POR_NOME["Sympla"]]), \
         mock.patch.object(agregador, "_via_navegador", navegador):
        inicio = relogio()
        asyncio.get_running_loop().call_later(0.2, cancelar.set)
        r = await agregador.coletar(["Itajaí"], cancelar)
        return relogio() - inicio < 2, r.eventos

checar("!parar interrompe na hora", asyncio.run(cancelar_no_meio()), (True, []))


async def um_site_quebrado():
    async def ok(_http, _alvo):
        return [ev("Festa")]

    async def quebrado(_http, _alvo):
        raise agregador.LayoutMudou("nenhum card")
    agregador.limpar_cache()
    sites = [agregador.SITE_POR_NOME[n] for n in ("Sympla", "Zig")]
    with mock.patch.object(agregador.sympla, "buscar", ok), mock.patch.object(agregador.zig, "buscar", quebrado), \
         mock.patch.object(agregador, "CATALOGO", sites):
        r = await agregador.coletar(["Itajaí"], asyncio.Event())
    agregador.limpar_cache()
    return len(r.eventos), r.erros

checar("site quebrado é denunciado e não derruba os outros", asyncio.run(um_site_quebrado()),
       (1, {"Zig": "o site mudou (nenhum card)"}))

print(f"\n{'=' * 60}\nFalhas: {falhas}")
sys.exit(1 if falhas else 0)
