"""Sympla — busca por cidade, já filtrada em "música e balada".

A lista não diz em que casa é a festa; o nome vem da página de cada evento
(poucas por vez) e fica guardado.
"""
import asyncio
import json
import re

from bs4 import BeautifulSoup

from .datas import parse_periodo
from .evento import Evento
from .helpers import canonizar_cidade, preco_para_float, slug
from .rede import LayoutMudou, baixar

NOME = "Sympla"
URL = "https://www.sympla.com.br/eventos"
_CASA = re.compile(r'"eventsAddress":\{"id":\d+,"name":("(?:[^"\\]|\\.)*")')

_casas: dict[str, str] = {}


async def _casa(http, fila, link: str) -> str:
    if link not in _casas:
        async with fila:
            m = _CASA.search(await baixar(http, link))
        _casas[link] = json.loads(m.group(1)).strip() if m else ""
    return _casas[link]


def _hora(texto: str) -> str:
    """'18h' -> '18:00', '19h30' -> '19:30'"""
    m = re.search(r"(\d{1,2})h(\d{2})?", texto)
    return f"{int(m.group(1)):02d}:{m.group(2) or '00'}" if m else ""


async def buscar(http, cidade) -> list[Evento]:
    html = await baixar(http, URL, params={"city": f"{slug(cidade)}-sc", "cl": "musica-e-balada"})
    cards = BeautifulSoup(html, "html.parser").select("[data-testid='event-card']")
    if not cards and "evento" not in html:
        raise LayoutMudou("nenhum card na busca")

    eventos = []
    for c in cards:
        a = c.select_one("h3 a[href]") or c.select_one("a[href*='/evento/']")
        ps = c.select("p")
        if not a or len(ps) < 2:
            continue
        quando = ps[0].get_text(" ", strip=True)     # "Dom, 27 dez · 18h" | "31 dez 2026 a 1 jan 2027"
        inicio, fim = parse_periodo(quando)
        # A Sympla escreve "26 a 27 dez" para uma festa que vira a madrugada
        if inicio and fim and (fim - inicio).days == 1:
            fim = None
        preco, img = c.select_one(".event-card-price"), c.select_one("img")
        eventos.append(Evento(
            nome=a.get_text(" ", strip=True), site=NOME, link=a["href"], data=inicio, data_fim=fim,
            hora=_hora(quando), cidade=canonizar_cidade(ps[1].get_text(" ", strip=True)),
            imagem=img.get("src", "") if img else "",
            preco_min=preco_para_float(preco.get_text(" ", strip=True)) if preco else None,
        ))
    fila = asyncio.Semaphore(4)
    casas = await asyncio.gather(*(_casa(http, fila, e.link) for e in eventos), return_exceptions=True)
    for ev, casa in zip(eventos, casas):
        ev.local = casa if isinstance(casa, str) else ""
    return eventos
