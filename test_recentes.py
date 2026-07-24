"""Testa a lógica do !recentes e da busca por casa (sem Discord e sem rede).

Cobre: match de casa por pedaço do nome, classificação cidade-vs-casa,
conversão/estatística de preços e o pipeline de filtro por janela de dias.
"""
import sys
from datetime import date

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import discord

from scrapers import (
    JANELA_DIAS,
    casa_match,
    dentro_da_janela,
    eh_cidade,
    formatar_preco,
    parse_data_evento,
    preco_para_float,
    resumo_precos,
    tokens_casa,
)
from scrapers.coletor import ColetorCanal, embed_para_evento

HOJE = date(2026, 7, 24)
falhas = 0


def checar(rotulo, obtido, esperado):
    global falhas
    ok = obtido == esperado
    if not ok:
        falhas += 1
    print(f"  {'OK    ' if ok else 'FALHOU'} {rotulo:52} -> {obtido!r}")


print("=== MATCH DE CASA (o usuário digita pedaço do nome) ===")
for termo, alvo, esperado in [
    ("viva",            "Viva Beach Club",                 True),
    ("Viva Beach Club", "Viva Beach Club",                 True),
    ("viva beach",      "Viva Beach Club",                 True),
    ("VIVA",            "viva beach club",                 True),
    ("viva",            "VIVA RASA COM JONATAS FELIPE",    True),
    ("green",           "Greenvalley",                     True),
    ("green valley",    "Green Valley",                    True),
    ("surreal",         "Surreal Park",                    True),
    ("hike",            "Hike Brava Beach Club",           True),
    ("viva",            "Conviva Bar",                     False),  # não casa no meio
    ("viva",            "Posh Club",                       False),
    ("beach club",      "Posh Club",                       False),  # precisa de TODOS
]:
    checar(f"{termo!r} em {alvo!r}", casa_match(alvo, tokens_casa(termo)), esperado)

print("\n=== CIDADE vs CASA ===")
for termo, esperado in [
    ("Itajaí", True), ("Itajai", True), ("itajai", True),
    ("Florianópolis", True), ("praia brava", True), ("Balneario Camboriu", True),
    ("Viva Beach Club", False), ("viva", False), ("Surreal Park", False),
]:
    checar(f"eh_cidade({termo!r})", eh_cidade(termo), esperado)

print("\n=== PREÇOS ===")
for txt, esperado in [
    ("R$ 70,00", 70.0),
    ("R$ 140,00", 140.0),
    ("R$ 1.234,56", 1234.56),
    ("PISTA - Inteira R$ 90,00", 90.0),
    ("sem preço", None),
]:
    checar(f"preco_para_float({txt!r})", preco_para_float(txt), esperado)

checar("formatar_preco(1234.56)", formatar_preco(1234.56), "R$ 1.234,56")
checar("formatar_preco(70.0)", formatar_preco(70.0), "R$ 70,00")

stats = resumo_precos([
    [{"preco": "R$ 70,00"}, {"preco": "R$ 140,00"}],
    [{"preco": "R$ 90,00"}],
    [],
])
checar("media de 70/140/90", round(stats["media"], 2), 100.0)
checar("minimo", stats["minimo"], 70.0)
checar("maximo", stats["maximo"], 140.0)
checar("quantidade", stats["quantidade"], 3)
checar("resumo_precos sem preços", resumo_precos([[], []]), {})

print("\n=== COLETOR (embed -> dict) ===")


class MockEmbed:
    def __init__(self, **kw):
        self.title = kw.get("title", "")
        self.description = kw.get("description", "")
        self.url = kw.get("url", "")
        self.footer_text = ""
        self.fields = []

    def set_footer(self, text=""):
        self.footer_text = text

    def set_image(self, url=""):
        pass

    def add_field(self, name="", value="", inline=False):
        self.fields.append((name, value))


discord.Embed = MockEmbed

e = MockEmbed(
    title="🪩 Terraza Music Park | Bry Ortega",
    description="**📅 Data:** 25 de julho às 23:00\n**📍 Local:** Terraza — Florianópolis • SC\n**🏷️ Categoria:** Baladas",
    url="https://www.blueticket.com.br/evento/1/x",
)
e.set_footer(text="Blueticket")
ev = embed_para_evento(e)
checar("nome sem emoji", ev["nome"], "Terraza Music Park | Bry Ortega")
checar("data_texto", ev["data_texto"], "25 de julho às 23:00")
checar("local", ev["local"], "Terraza — Florianópolis • SC")
checar("site (rodapé)", ev["site"], "Blueticket")
checar("embed original preservado", ev["embed"] is e, True)


async def _coletar():
    canal = ColetorCanal()
    await canal.send("🔵 mensagem de status é ignorada")
    await canal.send(embed=e)
    return canal.eventos


import asyncio
coletados = asyncio.run(_coletar())
checar("ColetorCanal guarda só o evento", len(coletados), 1)

print("\n=== MAPA DE CASAS (casa -> cidade, evita varrer tudo) ===")
from scrapers import cidades_da_casa, nome_da_casa  # noqa: E402
from scrapers.casas import ja_mapeada  # noqa: E402

for termo, esperado in [
    ("viva",              ["Itajaí"]),
    ("Viva Beach Club",   ["Itajaí"]),
    ("surreal",           ["Camboriú"]),
    ("greenvalley",       ["Camboriú"]),
    ("hike",              ["Itajaí"]),
    ("panda",             ["Balneário Camboriú"]),
    ("posh",              ["Florianópolis"]),
    ("fenarreco",         ["Brusque"]),
    ("casa inexistente",  []),          # cai no modo lento
]:
    checar(f"cidades_da_casa({termo!r})", cidades_da_casa(termo), esperado)

# "music park" existe em duas cidades — melhor 2 que 8
checar("music park -> 2 cidades", sorted(cidades_da_casa("music park")),
       ["Balneário Camboriú", "Florianópolis"])

print("\n=== EXTRAIR CASA DO CAMPO 'local' ===")
for local, cidade, esperado in [
    # o nome da casa contém a cidade: não pode ser truncado
    ("Balbúrdia Cervejeira Itajaí - Itajaí/SC", "Itajaí", "Balbúrdia Cervejeira Itajaí"),
    ("Teatro Municipal de Itajaí — Itajaí • SC", "Itajaí", "Teatro Municipal de Itajaí"),
    # sufixo de localização normal
    ("Complexo Juistreet - Itajaí/SC", "Itajaí", "Complexo Juistreet"),
    ("VINÍCOLA VILLA PRANDO - Itajaí, SC", "Itajaí", "VINÍCOLA VILLA PRANDO"),
    ("Terraza - Music Park — Florianópolis • SC", "Florianópolis", "Terraza - Music Park"),
    ("Pavilhão da Fenarreco - Brusque, SC", "Brusque", "Pavilhão da Fenarreco"),
    # local sem casa nenhuma
    ("Itajaí - SC", "Itajaí", ""),
    ("Blumenau - SC", "Blumenau", ""),
]:
    checar(f"nome_da_casa({local[:34]!r})", nome_da_casa(local, cidade), esperado)

print("\n=== REGRESSÃO: local vazio não pode capturar a linha seguinte ===")
# Minha Entrada e eTicket Center montam "Local:" mesmo quando o local é vazio.
# Com \s* no regex, o Local capturava "**🏷️ Categoria:** ...".
e_sem_local = MockEmbed(
    title="🎫 Festa sem local",
    description="**📅 Data:** 25/07/2026\n**📍 Local:** \n**🏷️ Categoria:** Baladas",
    url="https://exemplo.com/e/1",
)
e_sem_local.set_footer(text="Minha Entrada")
ev_sl = embed_para_evento(e_sem_local)
checar("local vazio fica vazio", ev_sl["local"], "")
checar("categoria lida certo", ev_sl["categoria"], "Baladas")
checar("data não é afetada", ev_sl["data_texto"], "25/07/2026")

print("\n=== REGRESSÃO: nome de cidade não é casa ===")
for local, cidade in [
    ("BALNEARIO CAMBORIU - SC", "Camboriú"),     # cidade vizinha vazando
    ("Balneário Camboriú - SC", "Camboriú"),
    ("Florianópolis - SC", "Florianópolis"),
    ("Blumenau - SC", "Camboriú"),
]:
    checar(f"nome_da_casa({local!r}, {cidade!r})", nome_da_casa(local, cidade), "")

print("\n=== JÁ MAPEADA (nos dois sentidos) ===")
# o site devolve nome mais longo que o cadastrado
checar("'Hike Brava Beach Club Praia Brava'", ja_mapeada("Hike Brava Beach Club Praia Brava"), True)
checar("'Balbúrdia Cervejeira Itajaí'", ja_mapeada("Balbúrdia Cervejeira Itajaí"), True)
checar("'Teatro Municipal de Itajaí'", ja_mapeada("Teatro Municipal de Itajaí"), True)
checar("casa desconhecida", ja_mapeada("Bar do Zé Ninguém"), False)

print("\n=== PIPELINE: filtro pela janela de 4 dias ===")
AGENDA = [
    ("Festa hoje",        "24 de julho",            True),
    ("Festa amanhã",      "25/07/2026 16:00",       True),
    ("Sab que vem",       "Sab, 27/Jul às 15h",     True),
    ("Fora da janela",    "28 de julho",            False),
    ("Mês que vem",       "16 Agos",                False),
    ("Card de casa",      "2026",                   False),
]
for nome, data_txt, esperado in AGENDA:
    d = parse_data_evento(data_txt, hoje=HOJE)
    checar(f"{nome} ({data_txt})", dentro_da_janela(d, HOJE, JANELA_DIAS), esperado)

print(f"\n{'='*60}")
print(f"Falhas: {falhas}")
sys.exit(1 if falhas else 0)
