"""eTicket Center — uma página por categoria, do Brasil todo.

Em dez/2026 o site estava sem nenhum evento publicado em nenhuma categoria,
então a leitura do card segue o formato antigo e não pôde ser conferida.
"""
import asyncio
import re
import urllib.parse

from bs4 import BeautifulSoup

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar

NOME = "eTicket Center"
BASE_URL = "https://www.eticketcenter.com.br"
CATEGORIAS = {"festa": "Festa", "show": "Show", "festival": "Festival"}

# /eventos/{categoria}/{slug}/{data}/{hora}/
_LINK_EVENTO = re.compile(r"/eventos/[^/]+/[^/]+/[^/]+")


async def buscar(http, _alvo) -> list[Evento]:
    paginas = await asyncio.gather(*(baixar(http, f"{BASE_URL}/eventos/{c}/") for c in CATEGORIAS))
    eventos = {}
    for html, categoria in zip(paginas, CATEGORIAS.values()):
        cards = [a for a in BeautifulSoup(html, "html.parser").select("a[href*='/eventos/']")
                 if _LINK_EVENTO.search(a["href"])]
        if not cards and "Localizamos" not in html:
            raise LayoutMudou(f"nenhum card em {categoria}")
        for a in cards:
            linhas = list(a.stripped_strings) or list(a.parent.stripped_strings)
            onde = next((l for l in linhas if re.search(r"/\s*SC\b", l)), "")
            if not linhas or not onde:
                continue
            casa, _, cidade = onde.rpartition(" - ")
            inicio, fim = parse_periodo(next((l for l in linhas[1:] if re.search(r"\d/\d", l)), ""))
            link = urllib.parse.urljoin(BASE_URL, a["href"])
            eventos.setdefault(link, Evento(
                nome=linhas[0], site=NOME, link=link, data=inicio, data_fim=fim,
                local=casa, cidade=canonizar_cidade(cidade), categoria=categoria,
            ))
    return list(eventos.values())
