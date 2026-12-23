"""Minha Entrada — a agenda lista SC inteira, mas sem dizer a cidade.

A cidade só aparece na página de cada evento (JSON-LD), então ela é lida em
paralelo e guardada: o endereço de um evento não muda.
"""
import asyncio
import re

from bs4 import BeautifulSoup

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade
from .rede import LayoutMudou, baixar, eventos_schema

NOME = "Minha Entrada"
BASE_URL = "https://www.minhaentrada.com.br"
CATEGORIAS = {"2": "Balada", "6": "Festa", "3": "Show", "9": "Festival", "8": "Réveillon"}

_cidades: dict[str, str] = {}


async def _cidade(http, link: str) -> str:
    if link not in _cidades:
        for e in eventos_schema(await baixar(http, link)):
            endereco = (e.get("location") or {}).get("address") or {}
            _cidades[link] = canonizar_cidade(endereco.get("addressLocality") or "")
            break
    return _cidades.get(link, "")


async def buscar(http, _alvo) -> list[Evento]:
    paginas = await asyncio.gather(*(
        baixar(http, f"{BASE_URL}/agenda-geral", params={"estado": "SC", "categoria": c}) for c in CATEGORIAS
    ))
    eventos: dict[str, Evento] = {}
    for html, categoria in zip(paginas, CATEGORIAS.values()):
        if "agenda-geral" not in html:
            raise LayoutMudou("a página da agenda não é mais a mesma")
        for card in BeautifulSoup(html, "html.parser").select(".card-agenda-geral"):
            a, titulo = card.select_one("a[href*='/evento/']"), card.select_one("h4")
            if not a or not titulo:
                continue
            link = BASE_URL + a["href"] if a["href"].startswith("/") else a["href"]
            texto = card.get_text(" ", strip=True)
            hora = re.search(r"Abertura\s+(\d{1,2}:\d{2})", texto)
            dia = re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", texto)
            local, img = card.select("p[title]"), card.select_one("img")
            inicio, fim = parse_periodo(dia.group(0) if dia else "")
            eventos.setdefault(link, Evento(
                nome=titulo.get_text(" ", strip=True), site=NOME, link=link,
                data=inicio, data_fim=fim, hora=hora.group(1) if hora else "",
                local=local[-1]["title"].strip() if local else "",
                categoria=categoria, imagem=img.get("src", "") if img else "",
            ))
    lista = list(eventos.values())
    cidades = await asyncio.gather(*(_cidade(http, e.link) for e in lista), return_exceptions=True)
    for ev, cidade in zip(lista, cidades):
        ev.cidade = cidade if isinstance(cidade, str) else ""
    return lista
